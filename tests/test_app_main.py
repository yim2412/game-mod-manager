"""시작점(main.py): 인자에 따라 어디로 가는지, exe 확인의 종료 코드, 크래시 기록.

여기가 깨지면 개발 실행에서는 안 보이고 배포판에서만 드러난다 — 구독 worker 와 --smoke 는 exe 만 쓰는 길이다.
진짜 창·진짜 게임 폴더는 쓰지 않는다(가짜 창으로 바꿔 끼운다).
"""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))

try:
    from PySide6 import QtWidgets
    from PySide6.QtCore import Qt
except ImportError:
    QtWidgets = None

from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

if QtWidgets is not None:
    import main  # noqa: E402
    import window  # noqa: E402
    from core import steamugc  # noqa: E402


class FakeApp:
    def __init__(self, args):
        pass

    def processEvents(self):
        pass


def fake_window(view=None, error=None):
    class W:
        def __init__(self):
            self.view = view
            self.runner = SimpleNamespace(wait=lambda: None)
            self.games = SimpleNamespace(count=lambda: 3)
            self.title = SimpleNamespace(text=lambda: "가짜 게임")
            self.table = SimpleNamespace(rowCount=lambda: 7)

        def __setattr__(self, k, v):
            super().__setattr__(k, v)
            if k == "_show_error" and error is not None:      # 창이 불러오다 실패한 것처럼
                v("불러오기", error, "자취")
    return W


@unittest.skipIf(QtWidgets is None, "PySide6 없음")
class MainTest(Tmp):
    def setUp(self):
        super().setUp()
        self.calls = []

        def no_window(*a):
            raise AssertionError("창을 띄우면 안 되는 길에서 창을 띄웠다")
        for p in (Patch(steamugc, "worker_main", lambda a: self.calls.append(("worker", a)) or 5),
                  Patch(QtWidgets, "QApplication", no_window)):
            p.__enter__()
            self.addCleanup(p.__exit__)

    def test_worker_flag(self):
        self.assertEqual(main.main([steamugc.WORKER_FLAG, "480", "x.dll", "1"]), 5)     # worker 의 종료 코드를 그대로
        self.assertEqual(self.calls, [("worker", ["480", "x.dll", "1"])])

    def test_smoke_flag(self):
        with Patch(main, "smoke", lambda out: self.calls.append(("smoke", out)) or 6):
            self.assertEqual(main.main(["--smoke", "o.txt"]), 6)
            self.assertEqual(self.calls, [("smoke", Path("o.txt"))])
            for args in ([], ["--smoke"], ["--other", "o.txt"]):                         # 그 밖에는 창으로 간다
                with self.assertRaisesRegex(AssertionError, "창을 띄웠다"):
                    main.main(args)
        self.assertEqual(len(self.calls), 1)

    def run_smoke(self, win, timeout_s=5):
        out = self.root / "smoke.txt"
        with Patch(QtWidgets, "QApplication", FakeApp), Patch(window, "MainWindow", win):
            rc = main.smoke(out, timeout_s)
        return rc, out.read_text(encoding="utf-8")

    def test_smoke_result(self):
        rc, text = self.run_smoke(fake_window(view=object()))
        self.assertEqual(rc, 0)
        self.assertIn("[OK]", text)
        self.assertIn("games=3 title=가짜 게임 rows=7", text)

        rc, text = self.run_smoke(fake_window(error=ValueError("깨진 목록")))             # 실패를 성공으로 알리면 빌드가 통과한다
        self.assertEqual(rc, 1)
        self.assertIn("[FAIL]", text)
        self.assertIn("깨진 목록", text)

        rc, text = self.run_smoke(fake_window(view=object(), error=ValueError("뜨긴 했다")))
        self.assertEqual((rc, "[FAIL]" in text), (1, True))                              # 창이 떠도 오류가 있으면 실패

        rc, text = self.run_smoke(fake_window(), timeout_s=0.1)                          # 끝내 못 읽으면 기다리다 실패
        self.assertEqual((rc, "[FAIL]" in text), (1, True))

    def test_crash_log_appends(self):
        for word in ("첫째", "둘째"):
            try:
                raise RuntimeError(word)
            except RuntimeError:
                p = main.write_crash(*sys.exc_info())
        text = p.read_text(encoding="utf-8")
        self.assertLess(text.index("RuntimeError: 첫째"), text.index("RuntimeError: 둘째"))   # 앞 기록을 덮지 않는다
        self.assertIn(self.root, p.parents)

    def test_item_alignment(self):
        center = Qt.AlignmentFlag.AlignCenter.value
        self.assertEqual(window._item(3, True).textAlignment(), center)
        self.assertNotEqual(window._item(3).textAlignment(), center)
        self.assertEqual(window._item(None).text(), "")


if __name__ == "__main__":
    unittest.main()
