"""자동 구독: dll 고르기·받기 기다리기(가짜 Steam·가짜 시계)·따로 띄운 프로세스 주고받기. 진짜 Steam 은 부르지 않는다."""

import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from core import steamugc  # noqa: E402
from core.steamugc import BUSY, DOWNLOADING, INSTALLED, SUBSCRIBED  # noqa: E402
from test_core import Tmp  # noqa: E402

NEW = b"...SteamAPI_SteamUGC_v016...SteamAPI_SteamUGC_v014..."
OLD = b"...SteamAPI_ISteamClient_GetISteamUGC..."


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class FakeApi:
    """번호마다 상태 줄을 차례로 돌려준다(끝나면 마지막 것을 계속)."""

    def __init__(self, script):
        self.script = {k: list(v) for k, v in script.items()}
        self.subscribed, self.pumps = [], 0

    def subscribe(self, w):
        self.subscribed.append(w)

    def pump(self):
        self.pumps += 1

    def state(self, w):
        s = self.script[w]
        return s.pop(0) if len(s) > 1 else s[0]


class WaitTest(unittest.TestCase):
    def run_wait(self, script, **kw):
        c, events = Clock(), []
        api = FakeApi(script)
        out = steamugc.wait_items(api, list(script), events.append, clock=c, sleep=c.sleep,
                                  timeout=kw.get("timeout", 100), stall=kw.get("stall", 10), poll=1)
        return out, events, api, c

    def test_installs_after_progress(self):
        done = (SUBSCRIBED | INSTALLED, 10, 10)
        out, events, api, _ = self.run_wait({7: [(SUBSCRIBED | DOWNLOADING, 0, 10), (SUBSCRIBED | DOWNLOADING, 5, 10), done]})
        self.assertEqual(out, {"7": "installed"})
        self.assertEqual(api.subscribed, [7])
        self.assertIn({"id": "7", "event": "installed", "got": 10, "total": 10}, events)

    def test_installed_but_still_busy_keeps_waiting(self):
        # 이미 깔린 모드에 업데이트가 걸려 있으면(설치됨 + 받는 중) 끝난 게 아니다
        for busy in (8, 16, 32):
            out, _, api, c = self.run_wait({1: [(SUBSCRIBED | INSTALLED | busy, 1, 2)] * 3 + [(SUBSCRIBED | INSTALLED, 2, 2)]})
            self.assertEqual(out, {"1": "installed"})
            self.assertGreaterEqual(c.t, 3)
        self.assertEqual(BUSY, 8 | 16 | 32)

    def test_not_subscribed_is_not_done(self):
        out, _, _, _ = self.run_wait({1: [(INSTALLED, 0, 0)]}, stall=5)
        self.assertEqual(out, {"1": "stalled"})                     # 깔려 있어도 구독이 안 걸렸으면 성공이 아니다

    def test_stall_and_timeout(self):
        out, events, _, c = self.run_wait({1: [(SUBSCRIBED, 0, 0)]}, stall=5)
        self.assertEqual(out, {"1": "stalled"})
        self.assertLess(c.t, 10)
        moving = [(SUBSCRIBED | DOWNLOADING, i, 1000) for i in range(200)]
        out, _, _, c = self.run_wait({2: moving}, timeout=20, stall=5)
        self.assertEqual(out, {"2": "timeout"})                     # 움직이고 있어도 전체 상한은 넘지 않는다
        self.assertLess(c.t, 25)

    def test_many_items_finish_independently(self):
        out, _, _, _ = self.run_wait({1: [(SUBSCRIBED | INSTALLED, 1, 1)], 2: [(SUBSCRIBED, 0, 0)]}, stall=3)
        self.assertEqual(out, {"1": "installed", "2": "stalled"})


class DllTest(Tmp):
    def lay(self, appid, folder, rel, content):
        lib = self.root / "Steam"
        (lib / "steamapps").mkdir(parents=True, exist_ok=True)
        (lib / "steamapps" / f"appmanifest_{appid}.acf").write_text(
            f'"AppState"\n{{\n\t"appid"\t"{appid}"\n\t"installdir"\t"{folder}"\n}}\n', encoding="utf-8")
        p = lib / "steamapps" / "common" / folder / rel / "steam_api64.dll"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        return lib, p

    def test_accessor_name_picks_newest(self):
        _, p = self.lay("1", "G", "bin", NEW)
        self.assertEqual(steamugc.accessor_name(p), "SteamAPI_SteamUGC_v016")
        self.assertIsNone(steamugc.accessor_name(p.with_name("없음.dll")))

    def test_own_game_first_then_others_old_skipped(self):
        steam, old = self.lay("289070", "Civ", "Base/Binaries/Win64Steam", OLD)
        _, other = self.lay("529340", "Vic", "binaries", NEW)
        self.assertEqual(steamugc.find_dll("289070", steam), other)        # 문명 6 dll 은 옛날 것 → 다른 게임 것
        old.write_bytes(NEW)
        self.assertEqual(steamugc.find_dll("289070", steam), old)          # 제 것이 쓸 만하면 제 것
        other.write_bytes(OLD)
        old.write_bytes(OLD)
        self.assertIsNone(steamugc.find_dll("289070", steam))

    def test_depth_limit(self):
        steam, deep = self.lay("1", "G", "a/b/c/d/e", NEW)
        self.assertIsNone(steamugc.find_dll("1", steam))


class FakeFn:
    def __init__(self, ret=0, fn=None):
        self.ret, self.fn, self.calls = ret, fn, []

    def __call__(self, *a):
        self.calls.append(a)
        return self.fn(*a) if self.fn else self.ret


class FakeLib:
    """steam_api64.dll 대신. flat=True 면 새 판(InitFlat), 아니면 옛 Init."""

    def __init__(self, flat=True, init_ok=True, ugc=1234):
        if flat:
            self.SteamAPI_InitFlat = FakeFn(fn=lambda buf: 0 if init_ok else (buf.__setattr__("value", b"no steam"), 1)[1])
        else:
            self.SteamAPI_Init = FakeFn(init_ok)
        self.SteamAPI_SteamUGC_v016 = FakeFn(ugc)
        self.SteamAPI_Shutdown = FakeFn()
        self.SteamAPI_RunCallbacks = FakeFn()
        for n in ("SubscribeItem", "DownloadItem", "GetItemState", "GetItemDownloadInfo"):
            setattr(self, f"SteamAPI_ISteamUGC_{n}", FakeFn(5 if n == "GetItemState" else True))


class SteamApiTest(Tmp):
    def make(self, **kw):
        dll = self.root / "steam_api64.dll"
        dll.write_bytes(NEW)
        lib = FakeLib(**kw)
        return lib, (lambda path: lib), dll

    def test_new_and_old_init_paths(self):
        for flat in (True, False):
            lib, load, dll = self.make(flat=flat)
            api = steamugc.SteamApi(dll, "529340", loader=load)
            self.assertEqual(api.ugc, 1234)
            api.subscribe(77)
            self.assertEqual(lib.SteamAPI_ISteamUGC_SubscribeItem.calls, [(1234, 77)])
            self.assertEqual(lib.SteamAPI_ISteamUGC_DownloadItem.calls, [(1234, 77, True)])   # 받기를 앞으로 당긴다
            self.assertEqual(api.state(77)[0], 5)
            api.close()
            self.assertEqual(len(lib.SteamAPI_Shutdown.calls), 1)
        self.assertEqual(steamugc.os.environ["SteamAppId"], "529340")       # 대상 게임 번호로 붙는다

    def test_init_failures_are_human_and_shut_down(self):
        for kw in ({"flat": True, "init_ok": False}, {"flat": False, "init_ok": False}):
            _, load, dll = self.make(**kw)
            with self.assertRaises(steamugc.SteamError) as cm:
                steamugc.SteamApi(dll, "1", loader=load)
            self.assertIn("Steam 에 연결하지 못했습니다", str(cm.exception))
        _, load, dll = self.make(ugc=None)
        lib = load(None)
        with self.assertRaises(steamugc.SteamError) as cm:
            steamugc.SteamApi(dll, "1", loader=load)
        self.assertIn("창작마당 기능", str(cm.exception))
        self.assertEqual(len(lib.SteamAPI_Shutdown.calls), 1)               # 붙었다가 실패하면 풀고 나간다
        old = self.root / "old.dll"
        old.write_bytes(OLD)
        with self.assertRaises(steamugc.SteamError):
            steamugc.SteamApi(old, "1", loader=lambda p: self.fail("옛 dll 은 올리지도 않는다"))


class FakeProc:
    def __init__(self, lines):
        self.stdout = io.StringIO("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines) + "깨진 줄\n")
        self.waited = False

    def wait(self):
        self.waited = True


class SubscribeTest(unittest.TestCase):
    def call(self, lines, **kw):
        seen, events = {}, []

        def popen(cmd, **k):
            seen.update(cmd=cmd, **k)
            seen["proc"] = FakeProc(lines)
            return seen["proc"]

        out = steamugc.subscribe("289070", ["111", "222"], events.append, dll=Path("x.dll"), popen=popen, **kw)
        return out, events, seen

    def test_result_and_events(self):
        out, events, seen = self.call([{"id": "111", "event": "subscribed"}, {"result": {"111": "installed"}}])
        self.assertEqual(out, {"111": "installed", "222": "failed"})       # 결과에 없는 번호는 실패
        self.assertEqual(events, [{"id": "111", "event": "subscribed"}])
        self.assertEqual(seen["cmd"][-4:], ["289070", "x.dll", "111", "222"])
        self.assertEqual(seen["encoding"], "utf-8")
        self.assertTrue(seen["proc"].waited)

    def test_error_line_raises_human_message(self):
        with self.assertRaises(steamugc.SteamError) as cm:
            self.call([{"error": "Steam 에 연결하지 못했습니다."}])
        self.assertIn("Steam", str(cm.exception))

    def test_worker_died_means_failed(self):
        out, _, _ = self.call([])
        self.assertEqual(out, {"111": "failed", "222": "failed"})

    def test_no_dll(self):
        orig = steamugc.find_dll
        steamugc.find_dll = lambda appid, steam=None: None
        try:
            with self.assertRaises(steamugc.SteamError):
                steamugc.subscribe("1", ["5"], popen=lambda *a, **k: self.fail("띄우면 안 된다"))
        finally:
            steamugc.find_dll = orig
        self.assertEqual(steamugc.subscribe("1", []), {})

    def test_real_worker_process_reports_bad_dll(self):
        # 진짜로 worker 를 띄운다(Steam 은 안 부른다): 쓸 수 없는 dll → 사람 말 오류 한 줄
        with self.assertRaises(steamugc.SteamError) as cm:
            steamugc.subscribe("289070", ["1"], dll=ROOT / "README.md")
        self.assertIn("옛날 판", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
