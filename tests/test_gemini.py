"""번역 2단계: Gemini 연결·HTTP·키 암호화·번역 설정. 인터넷을 쓰지 않는다(가짜 통신, 내 PC 안의 임시 서버)."""

import http.server
import json
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from core import secret, settings  # noqa: E402
from translate import config, engine, gemini  # noqa: E402
from translate import http as thttp  # noqa: E402
from translate.memory import Memory  # noqa: E402
from translate.providers import AuthError, ProviderError, QuotaExceeded  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

KEY = "AIzaTEST-secret-key-0123456789"


class FakeNet:
    """(method, url, headers, body) 를 기록하고 정해 둔 답을 차례로 돌려준다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, json.loads(body) if body else None))
        a = self.answers.pop(0)
        status, payload = a[0], a[1]
        hdr = a[2] if len(a) > 2 else {}
        return status, hdr, json.dumps(payload).encode("utf-8") if not isinstance(payload, bytes) else payload


def ok_reply(items):
    return (200, {"candidates": [{"content": {"parts": [{"text": json.dumps(items, ensure_ascii=False)}]},
                                  "finishReason": "STOP"}]})


def err(status, message="", status_text="", details=None, headers=None):
    return (status, {"error": {"code": status, "message": message, "status": status_text, "details": details or []}},
            headers or {})


class ModelsTest(unittest.TestCase):
    def test_list_filters_and_pages(self):
        net = FakeNet(
            (200, {"models": [{"name": "models/gemini-a-flash", "supportedGenerationMethods": ["generateContent"]},
                              {"name": "models/embed-1", "supportedGenerationMethods": ["embedContent"]}],
                   "nextPageToken": "P2"}),
            (200, {"models": [{"name": "models/gemini-b-flash-lite", "supportedGenerationMethods": ["generateContent", "countTokens"]}]}))
        self.assertEqual(gemini.list_models(KEY, net), ["gemini-a-flash", "gemini-b-flash-lite"])
        self.assertIn("pageToken=P2", net.calls[1][1])
        self.assertEqual(net.calls[0][2]["x-goog-api-key"], KEY)       # 키는 헤더로
        self.assertNotIn(KEY, net.calls[0][1])                          # 주소에는 없다(기록·오류에 남지 않게)

    def test_endless_paging_is_capped(self):
        page = (200, {"models": [], "nextPageToken": "again"})
        net = FakeNet(*[page] * 25)
        gemini.list_models(KEY, net)
        self.assertEqual(len(net.calls), 20)

    def test_bad_key(self):
        with self.assertRaises(AuthError):
            gemini.list_models(KEY, FakeNet(err(400, "API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT")))

    def test_pick_default(self):
        ms = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.1-flash-lite-preview",
              "gemini-3.1-pro", "gemini-3.1-flash-image"]
        self.assertEqual(gemini.pick_default(ms), "gemini-3.1-flash-lite")        # 가장 새 정식 flash-lite
        self.assertEqual(gemini.pick_default(["gemini-3.1-pro", "gemini-3.1-flash"]), "gemini-3.1-flash")
        self.assertEqual(gemini.pick_default(["gemini-9-flash-lite-preview"]), "gemini-9-flash-lite-preview")  # 미리보기뿐이면 그거라도
        self.assertEqual(gemini.pick_default(["other"]), "other")
        self.assertIsNone(gemini.pick_default([]))


class TranslateTest(unittest.TestCase):
    def test_request_shape_and_reply(self):
        net = FakeNet(ok_reply(["⟦0⟧ 금", "안녕"]))
        p = gemini.GeminiProvider(KEY, "gemini-x-flash-lite", net)
        self.assertEqual(p.translate(["⟦0⟧ gold", "hi"], "english", [("gold", "금")]), ["⟦0⟧ 금", "안녕"])
        method, url, headers, body = net.calls[0]
        self.assertEqual((method, url.endswith("/models/gemini-x-flash-lite:generateContent")), ("POST", True))
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")
        prompt = body["contents"][0]["parts"][0]["text"]
        self.assertIn("gold => 금", prompt)
        self.assertIn('["⟦0⟧ gold", "hi"]', prompt)

    def test_blocked_truncated_and_wrong_count(self):
        cases = [((200, {"candidates": [], "promptFeedback": {"blockReason": "SAFETY"}}), "SAFETY"),
                 ((200, {"candidates": [{"content": {"parts": [{"text": "[\"가\""}]}, "finishReason": "MAX_TOKENS"}]}), "잘렸"),
                 (ok_reply(["하나만"]), "개수"),
                 ((200, b"not json"), "읽지 못")]
        for answer, word in cases:
            with self.assertRaises(ProviderError) as cm:
                gemini.GeminiProvider(KEY, "m", FakeNet(answer)).translate(["a", "b"], "english", [])
            self.assertIn(word, str(cm.exception))

    def test_error_mapping_and_key_never_in_message(self):
        per_day = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]
        retry = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"}]
        cases = [
            (err(403, "permission denied"), AuthError, None),
            (err(401, "unauthenticated"), AuthError, None),
            (err(429, "quota", "RESOURCE_EXHAUSTED", per_day), QuotaExceeded, True),
            (err(429, "rate", "RESOURCE_EXHAUSTED", retry), QuotaExceeded, False),
            (err(429, "rate", "RESOURCE_EXHAUSTED", headers={"retry-after": "9"}), QuotaExceeded, False),
            (err(404, "model not found"), ProviderError, None),
            (err(503, "unavailable"), ProviderError, None),
            (err(400, "bad request"), ProviderError, None),
        ]
        for answer, typ, daily in cases:
            with self.assertRaises(typ, msg=answer) as cm:
                gemini.GeminiProvider(KEY, "m", FakeNet(answer)).translate(["a"], "english", [])
            self.assertNotIn(KEY, str(cm.exception))
            if typ is QuotaExceeded:
                self.assertEqual(cm.exception.daily, daily)
        for answer, word in ((err(404, "x"), "모델을 찾을 수 없습니다"), (err(503, "x"), "서버 오류(503)"),
                             (err(400, "bad"), "요청 오류(400)")):
            with self.assertRaises(ProviderError) as cm:
                gemini.GeminiProvider(KEY, "m", FakeNet(answer)).translate(["a"], "english", [])
            self.assertIn(word, str(cm.exception))   # 사람이 할 일이 다르다(모델 다시 고르기 · 기다리기)
        with self.assertRaises(QuotaExceeded) as cm:
            gemini.GeminiProvider(KEY, "m", FakeNet(err(429, "r", "RESOURCE_EXHAUSTED", retry))).translate(["a"], "english", [])
        self.assertEqual(cm.exception.retry_after, 17.0)
        with self.assertRaises(QuotaExceeded) as cm:
            gemini.GeminiProvider(KEY, "m", FakeNet(err(429, "r", headers={"retry-after": "9"}))).translate(["a"], "english", [])
        self.assertEqual(cm.exception.retry_after, 9.0)


class EngineWithGeminiTest(Tmp):
    def test_daily_quota_mid_run_keeps_done_and_stops(self):
        class E:
            def __init__(self, t):
                self.text = t
        es = {f"k{i}": E(f"Gain $X$ gold {i}") for i in range(3)}
        m = Memory("test-g", "m")
        per_day = [{"violations": [{"quotaId": "GenerateRequestsPerDay"}]}]
        net = FakeNet(ok_reply(["금 ⟦0⟧ 0"]), err(429, "quota", "RESOURCE_EXHAUSTED", per_day))
        with Patch(settings, "TRANSLATE_BATCH_ITEMS", 1):
            r = engine.run(engine.make_plan("english", es, m), gemini.GeminiProvider(KEY, "m", net), m, {}, sleep=lambda s: None)
        self.assertEqual(r.ok, 1)
        self.assertIn("자정", r.stopped)
        self.assertEqual(engine.translated(es, Memory("test-g", "m")), {"k0": "금 $X$ 0"})


class LocalServer:
    """127.0.0.1 임시 서버 — urllib 경로(상태 코드·헤더·본문)를 인터넷 없이 잰다."""

    def __init__(self, status, body, headers=None):
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                outer.got = (self.path, dict(self.headers), self.rfile.read(n))
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}/x"
        def serve_once():
            self.srv.handle_request()
            self.srv.server_close()

        threading.Thread(target=serve_once, daemon=True).start()


class HttpTest(unittest.TestCase):
    def test_ok_and_error_status_come_back_as_values(self):
        s = LocalServer(200, b'{"a":1}', {"X-Test": "1"})
        status, headers, body = thttp.request("POST", s.url, {"x-goog-api-key": KEY}, b"{}")
        self.assertEqual((status, headers.get("x-test"), body), (200, "1", b'{"a":1}'))
        self.assertEqual(s.got[1].get("User-Agent"), thttp.USER_AGENT)   # 개인정보 없는 이름
        s = LocalServer(429, b'{"error":{}}', {"Retry-After": "5"})
        status, headers, _ = thttp.request("POST", s.url, {}, b"{}")
        self.assertEqual((status, headers.get("retry-after")), (429, "5"))  # 예외가 아니라 값으로

    def test_connection_failure_is_provider_error(self):
        srv = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        port = srv.server_port
        srv.server_close()                                  # 아무도 안 듣는 포트
        with self.assertRaises(ProviderError) as cm:
            thttp.request("GET", f"http://127.0.0.1:{port}/", {}, None)
        self.assertIn("인터넷", str(cm.exception))


class SecretConfigTest(Tmp):
    def test_secret_roundtrip_broken_and_mask(self):
        t = secret.protect(KEY)
        self.assertNotIn(KEY, t)
        self.assertEqual(secret.unprotect(t), KEY)
        with self.assertRaises(secret.SecretError):
            secret.unprotect(t[:-8] + "AAAAAAA=")
        with self.assertRaises(secret.SecretError):
            secret.unprotect("@@깨짐@@")
        self.assertEqual(secret.mask(KEY), "…6789")
        self.assertEqual(secret.mask("short"), "…")

    def test_config_stores_only_ciphertext(self):
        self.assertFalse(config.load().has_key)
        cfg = config.set_key(config.Config(model="gemini-x"), "  " + KEY + "\n")
        config.save(cfg)
        raw = config._path().read_bytes()
        self.assertNotIn(KEY.encode(), raw)                 # 파일에 평문 키가 없다
        back = config.load()
        self.assertEqual((back.provider, back.model, config.key_of(back)), ("gemini", "gemini-x", KEY))
        self.assertFalse(config.set_key(back, "  ").has_key)  # 빈 키는 지움

    def test_make_provider_needs_key_and_model(self):
        with self.assertRaises(secret.SecretError):
            config.make_provider(config.Config(model="m"))
        with self.assertRaises(secret.SecretError):
            config.make_provider(config.set_key(config.Config(), KEY))
        with self.assertRaises(ValueError):
            config.make_provider(config.set_key(config.Config(provider="없음", model="m"), KEY))
        p = config.make_provider(config.set_key(config.Config(model="m"), KEY), FakeNet(ok_reply(["가"])))
        self.assertEqual(p.translate(["a"], "english", []), ["가"])

    def test_broken_config_file(self):
        config._path().parent.mkdir(parents=True, exist_ok=True)
        config._path().write_text("{깨짐", encoding="utf-8")
        self.assertEqual(config.load(), config.Config())


if __name__ == "__main__":
    unittest.main()
