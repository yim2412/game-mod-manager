"""새 버전 확인: 버전 비교·응답 해석·하루 한 번(캐시)·실패는 조용히. 실제 GitHub 에는 묻지 않는다(가짜 fetcher)."""

import json
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
import updatecheck as uc  # noqa: E402
from test_core import Tmp  # noqa: E402

PAGE = "https://github.com/yim2412/game-mod-manager/releases/tag/v0.9.0"


def body(**kw):
    d = {"tag_name": "v0.9.0", "html_url": PAGE, "draft": False, "prerelease": False}
    d.update(kw)
    return json.dumps(d).encode()


class VersionTest(unittest.TestCase):
    def test_compare(self):
        self.assertTrue(uc.is_newer("v0.10.0", "0.9.9"))        # 글자 비교면 틀린다
        self.assertFalse(uc.is_newer("v0.3.0", "0.3.0"))
        self.assertFalse(uc.is_newer("v0.2.0", "0.3.0"))
        self.assertFalse(uc.is_newer("최신", "0.3.0"))          # 모르는 형식은 알리지 않는다
        self.assertEqual(uc.parse_version(" v1.2.3 "), (1, 2, 3))

    def test_interpret(self):
        self.assertEqual(uc.interpret(200, body(), "0.3.0"), uc.Result(uc.NEWER, "v0.9.0", PAGE))
        self.assertEqual(uc.interpret(200, body(tag_name="v0.3.0"), "0.3.0").status, uc.LATEST)
        self.assertEqual(uc.interpret(200, body(tag_name="v0.2.0"), "0.3.0").status, uc.LATEST)   # 공개 전 판
        for status, b in [(404, b""), (403, b""), (200, b"{bad"), (200, b"[]"), (200, body(draft=True)),
                          (200, body(prerelease=True)), (200, body(tag_name="nightly")), (200, b"\xff")]:
            self.assertEqual(uc.interpret(status, b, "0.3.0").status, uc.UNKNOWN, (status, b))
        self.assertEqual(uc.interpret(200, body(), "개발판").status, uc.UNKNOWN)
        # 응답 속 주소가 우리 저장소 페이지가 아니면 열지 않고 릴리스 목록으로
        self.assertEqual(uc.interpret(200, body(html_url="https://evil.example/x"), "0.3.0").url, uc.RELEASES_URL)
        self.assertEqual(uc.interpret(200, body(html_url=None), "0.3.0").url, uc.RELEASES_URL)


class CheckTest(Tmp):
    def setUp(self):
        super().setUp()
        self.calls = 0
        self.t = 1000.0

    def fetcher(self, result=(200, None)):
        def f():
            self.calls += 1
            return result[0], (result[1] if result[1] is not None else body())
        return f

    def test_once_a_day_then_again(self):
        r = uc.check("0.3.0", fetcher=self.fetcher(), now=lambda: self.t)
        self.assertEqual((r.status, self.calls), (uc.NEWER, 1))
        self.t += 3600
        self.assertEqual(uc.check("0.3.0", fetcher=self.fetcher(), now=lambda: self.t), r)   # 같은 날은 기록으로
        self.assertEqual(self.calls, 1)
        uc.check("0.3.0", force=True, fetcher=self.fetcher(), now=lambda: self.t)           # 도움말 → 바로 묻기
        self.assertEqual(self.calls, 2)
        self.t += 25 * 3600
        uc.check("0.3.0", fetcher=self.fetcher(), now=lambda: self.t)
        self.assertEqual(self.calls, 3)
        # 프로그램을 새 판으로 바꾸면 그날이라도 다시 판정한다(기록의 판 번호가 다르다)
        self.assertEqual(uc.check("0.9.0", fetcher=self.fetcher(), now=lambda: self.t).status, uc.LATEST)
        self.assertEqual(self.calls, 4)

    def test_failures_are_quiet_and_cached_as_unknown(self):
        def boom():
            raise urllib.error.URLError("오프라인")
        self.assertEqual(uc.check("0.3.0", fetcher=boom, now=lambda: self.t).status, uc.UNKNOWN)
        self.assertEqual(uc.check("0.3.0", fetcher=self.fetcher(), now=lambda: self.t).status, uc.UNKNOWN)
        self.assertEqual(self.calls, 0)                                     # 실패도 하루는 다시 묻지 않는다(한도 보호)
        for exc in (TimeoutError(), ConnectionError(), OSError("x"), ValueError("x")):
            def raiser(e=exc):
                raise e
            self.assertEqual(uc.check("0.3.0", force=True, fetcher=raiser, now=lambda: self.t).status, uc.UNKNOWN)

    def test_broken_cache_is_ignored(self):
        p = uc._cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        for junk in ("{깨짐", "[1]", json.dumps({"checked": "어제", "current": "0.3.0", "tag": "v9.9.9"})):
            p.write_text(junk, encoding="utf-8")
            self.assertEqual(uc.check("0.3.0", fetcher=self.fetcher(), now=lambda: self.t).status, uc.NEWER)
        p.write_text(json.dumps({"checked": self.t, "current": "0.3.0", "tag": "엉망"}), encoding="utf-8")
        self.assertEqual(uc.check("0.3.0", fetcher=self.fetcher(), now=lambda: self.t).status, uc.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
