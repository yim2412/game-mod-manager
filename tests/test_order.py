"""모드 순서 바꾸기: 옮기기 계산 → 어댑터 쓰기 → 순서 창 → 본 창에서 적용까지. 가짜 런처 DB 만 쓴다."""

import os
import unittest
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))

try:
    from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
    from PySide6.QtGui import QDropEvent
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    QApplication = None

import adapters  # noqa: E402
import model  # noqa: E402
import test_app_smoke as smoke  # noqa: E402
from adapters import victoria3 as v3  # noqa: E402
from core import adapter, journal  # noqa: E402
from test_safety import Patch  # noqa: E402
from test_victoria3 import Vic3Base, loaded_ids, playset  # noqa: E402

if QApplication is not None:
    import order_ui  # noqa: E402
    import window  # noqa: E402


class MathTest(unittest.TestCase):
    def test_move(self):
        o = list("abcde")
        self.assertEqual(model.move_ids(o, {"d"}, 0), list("dabce"))
        self.assertEqual(model.move_ids(o, {"a"}, 5), list("bcdea"))
        self.assertEqual(model.move_ids(o, {"b"}, 4), list("acdbe"))         # 아래로: d 뒤, e 앞
        self.assertEqual(model.move_ids(o, {"e", "a"}, 3), list("bcaed"))    # 떨어진 둘도 모아서, 원래 앞뒤대로
        self.assertEqual(model.move_ids(o, {"b", "c"}, 2), o)                # 제자리에 놓으면 그대로

    def test_moved_is_only_what_was_moved(self):
        self.assertEqual(model.moved_ids(list("abcde"), list("eabcd")), {"e"})   # 번호는 다섯 개가 다 바뀐다
        self.assertEqual(model.moved_ids(list("abcde"), list("bcdea")), {"a"})
        self.assertEqual(model.moved_ids(list("abc"), list("abc")), set())
        self.assertEqual(model.moved_ids([], []), set())


class OrderBase(Vic3Base):
    def setUp(self):
        super().setUp()
        p = Patch(adapters, "REGISTRY", {**adapters.REGISTRY, "test-vic": v3.Victoria3Adapter})
        p.__enter__()
        self.addCleanup(p.__exit__)

    def view(self):
        v = model.GameView(self.game)
        v.load()
        return v


class WriteTest(OrderBase):
    def test_full_order_moves_disabled_too(self):
        v = self.view()
        self.assertEqual(v.saved_order, ["m-a", "m-b", "m-c", "m-d"])        # 플레이셋에 없는 m-e 는 빠진다
        v.set_order(["m-d", "m-c", "m-b", "m-a"])
        v.apply()
        self.assertEqual(playset(self.db), [("m-d", 1), ("m-c", 1), ("m-b", 0), ("m-a", 1)])
        self.assertEqual(loaded_ids(self.cl), ["m-d", "m-c", "m-a"])
        self.assertEqual(playset(self.db, "p2"), [("m-b", 1)])
        self.assertFalse(v.dirty())
        self.assertIn("순서: ", journal.recent("test-vic", 1)[0]["reason"])

    def test_only_disabled_moved(self):
        v = self.view()
        v.set_order(["m-b", "m-a", "m-c", "m-d"])
        self.assertTrue(v.dirty())
        self.assertEqual(v.new_state().active, self.ad.read_state().active)   # 켜진 순서만 보면 바뀐 것이 없다
        v.apply()
        self.assertEqual([m for m, _ in playset(self.db)], ["m-b", "m-a", "m-c", "m-d"])

    def test_lost_order_write_is_caught(self):
        v = self.view()
        v.set_order(["m-b", "m-a", "m-c", "m-d"])
        real = v3.Victoria3Adapter._write_state

        def forget(ad, new):
            real(ad, adapter.State(new.active, {k: x for k, x in new.extra.items() if k != "want_order"}))
        with Patch(v3.Victoria3Adapter, "_write_state", forget), self.assertRaises(adapter.WriteMismatch):
            v.apply()
        self.assertEqual([m for m, _ in playset(self.db)], ["m-a", "m-b", "m-c", "m-d"])

    def test_order_with_enable_and_disable(self):
        v = self.view()
        v.set("m-e", True)      # 플레이셋에 없던 것 → 맨 뒤
        v.set("m-b", True)
        v.set("m-a", False)
        v.set_order(["m-d", "m-a", "m-b", "m-c"])
        v.apply()
        self.assertEqual(playset(self.db), [("m-d", 1), ("m-a", 0), ("m-b", 1), ("m-c", 1), ("m-e", 1)])
        self.assertEqual(loaded_ids(self.cl), ["m-d", "m-b", "m-c", "m-e"])

    def test_back_and_forth_restores_everything(self):
        first = (playset(self.db), self.cl.read_bytes())
        v = self.view()
        for o in (["m-c", "m-a", "m-d", "m-b"], ["m-a", "m-b", "m-c", "m-d"]):
            v.set_order(o)
            v.apply()
        self.assertEqual((playset(self.db), self.cl.read_bytes()), first)

    def test_bad_order_refused(self):
        v = self.view()
        for bad in (["m-a"], ["m-a", "m-a", "m-c", "m-d"], ["m-a", "m-b", "m-c", "m-e"]):
            with self.assertRaises(ValueError):
                v.set_order(bad)
            with self.assertRaises(v3.Vic3Error):
                self.ad.with_order(self.ad.read_state(), bad)

    def test_discard_and_unsupported_game(self):
        v = self.view()
        v.set_order(["m-b", "m-a", "m-c", "m-d"])
        self.assertEqual([m.id for m in v.in_order()], ["m-b", "m-a", "m-c", "m-d", "m-e"])
        v.discard()
        self.assertFalse(v.dirty())
        self.assertFalse(adapter.GameAdapter.REORDER)
        with self.assertRaises(adapter.AdapterError):
            adapter.GameAdapter(self.game).with_order(self.ad.read_state(), [])


@unittest.skipIf(QApplication is None, "PySide6 없음")
class DialogTest(OrderBase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.v = self.view()
        self.d = order_ui.OrderDialog(self.v, {"m-c": "씨 모드"})
        self.d.show()
        self.addCleanup(self.d.close)

    def pick(self, *rows):
        self.d.list.clearSelection()
        for r in rows:
            self.d.list.item(r).setSelected(True)

    def shown(self):
        return [self.d.list.item(r).data(order_ui.ROLE_ID)[-1] for r in range(self.d.list.count())]

    def enabled(self):
        return [b.isEnabled() for b in (self.d.top_btn, self.d.up_btn, self.d.down_btn, self.d.bottom_btn, self.d.reset_btn)]

    def test_shows_order_names_and_off(self):
        self.assertEqual(self.shown(), list("abcd"))
        self.assertEqual(self.d.list.item(2).text(), "3.  씨 모드")
        dim = self.d.list.item(1).foreground().color().name()
        self.assertEqual(dim.lower(), order_ui.theme.TEXT_DIM.lower())
        self.assertNotEqual(self.d.list.item(0).foreground().color().name(), dim)
        self.assertEqual(self.enabled(), [False] * 5)                        # 고른 것이 없다

    def test_buttons(self):
        self.pick(2)
        self.assertEqual(self.enabled(), [True, True, True, True, False])
        self.d.up_btn.click()
        self.assertEqual(self.shown(), list("acbd"))
        self.assertEqual(self.d._rows(), [1])                                # 옮긴 줄이 골라진 채라 계속 누를 수 있다
        self.d.down_btn.click()
        self.assertEqual(self.shown(), list("abcd"))
        self.d.top_btn.click()
        self.assertEqual(self.shown(), list("cabd"))
        self.assertEqual(self.enabled(), [False, False, True, True, True])
        self.assertIn("1개", self.d.status.text())
        self.d.bottom_btn.click()
        self.assertEqual(self.shown(), list("abdc"))
        self.assertEqual(self.enabled(), [True, True, False, False, True])
        self.d.reset_btn.click()
        self.assertEqual(self.shown(), list("abcd"))
        self.assertIn("없음", self.d.status.text())
        self.assertEqual(self.v.order, self.v.saved_order)                   # 확인 전에는 본 창에 아무 일도 없다

    def test_several_move_together(self):
        self.pick(1, 3)
        self.d.up_btn.click()
        self.assertEqual(self.shown(), list("bdac"))

    def drop(self, pos):
        e = QDropEvent(QPointF(pos), Qt.DropAction.MoveAction, QMimeData(), Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
        self.d.list.dropEvent(e)
        self.app.processEvents()
        return e

    def test_drop(self):
        rect = lambda r: self.d.list.visualItemRect(self.d.list.item(r))  # noqa: E731
        self.pick(3)
        e = self.drop(rect(1).topLeft() + QPoint(5, 2))                      # 둘째 줄 위쪽 → 그 앞
        self.assertEqual(self.shown(), list("adbc"))
        self.assertEqual(e.dropAction(), Qt.DropAction.IgnoreAction)         # Move 로 남으면 Qt 가 끈 줄을 지운다
        self.pick(0)
        self.drop(rect(2).bottomLeft() + QPoint(5, -2))                      # 셋째 줄 아래쪽 → 그 뒤
        self.assertEqual(self.shown(), list("dbac"))
        self.pick(0)
        self.drop(QPoint(5, rect(3).bottom() + 40))                          # 빈 곳 → 맨 뒤
        self.assertEqual(self.shown(), list("bacd"))
        self.d.list.clearSelection()
        self.drop(rect(0).topLeft() + QPoint(5, 2))
        self.assertEqual(self.shown(), list("bacd"))


@unittest.skipIf(QApplication is None, "PySide6 없음")
class WindowTest(OrderBase):
    """본 창: 버튼 → 순서 창 → 표시 → 적용."""

    setUpClass = classmethod(lambda cls: setattr(cls, "app", QApplication.instance() or QApplication([])))
    wait = smoke.WindowSmoke.wait
    row_of = smoke.WindowSmoke.row_of

    def setUp(self):
        super().setUp()
        self.asked, self.details = [], []
        self.pick = ["m-d", "m-a", "m-b", "m-c"]
        self.answer = order_ui.OrderDialog.DialogCode.Accepted

        def run(dlg):
            dlg.order = list(self.pick)
            return self.answer

        def box(b):
            self.asked.append(b.text())
            self.details.append(b.detailedText())
            return QMessageBox.StandardButton.Ok
        for p in (Patch(window, "game_entries", lambda: [model.GameEntry(self.game, "가짜 빅토리아", True, True)]),
                  Patch(window.gameart, "load", lambda appid, root=None: None),
                  Patch(order_ui.OrderDialog, "exec", run), Patch(QMessageBox, "exec", box),
                  Patch(QMessageBox, "information", staticmethod(lambda *a, **k: None))):
            p.__enter__()
            self.addCleanup(p.__exit__)
        self.w = window.MainWindow()
        self.errors = []
        self.w._show_error = lambda title, e, tb: self.errors.append(model.human_error(e))
        self.w.show()
        self.wait(lambda: self.w.view is not None)

    def tearDown(self):
        self.w.runner.wait()
        self.w.view.discard()
        self.w.close()
        super().tearDown()

    def text(self, mod_id, col):
        return self.w.table.item(self.row_of(mod_id), col).text()

    def test_change_show_apply(self):
        self.assertTrue(self.w.order_btn.isVisible() and self.w.order_btn.isEnabled())
        self.w.order_btn.click()
        self.assertEqual([self.row_of(i) for i in self.pick], [0, 1, 2, 3])  # 새 순서대로 보인다
        self.assertEqual([self.text(i, window.COL_ORDER) for i in self.pick], ["1", "2", "3", "4"])
        self.assertEqual(self.text("m-e", window.COL_ORDER), "")
        self.assertIn("순서 바뀜", self.text("m-d", window.COL_NOTE))
        self.assertNotIn("순서 바뀜", self.text("m-a", window.COL_NOTE))     # 밀려난 줄은 표시하지 않는다
        self.assertEqual(self.w.table.item(0, 0).background().color(), window.CHANGED_BG.color())
        self.assertIn("순서 1", self.w.pending_label.text())
        self.w.filter.setCurrentText("바꾼 것")
        self.assertEqual(self.w._shown_ids(), ["m-d"])
        self.w.filter.setCurrentText("전체")
        self.assertEqual(playset(self.db)[0], ("m-a", 1))                    # 적용 전에는 파일이 그대로다
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())
        self.assertEqual(self.errors, [])
        self.assertIn("순서 1개", self.asked[0])
        self.assertIn("D 모드: 4 → 1", self.details[0])
        self.assertEqual([m for m, _ in playset(self.db)], self.pick)
        self.assertFalse(self.w.apply_btn.isEnabled())
        self.assertNotIn("순서", self.w.pending_label.text())

    def test_cancel_and_discard(self):
        self.answer = order_ui.OrderDialog.DialogCode.Rejected
        self.w.order_btn.click()
        self.assertFalse(self.w.view.dirty())
        self.answer = order_ui.OrderDialog.DialogCode.Accepted
        self.w.order_btn.click()
        self.assertTrue(self.w.discard_btn.isEnabled())
        self.w._discard()
        self.assertEqual(self.row_of("m-a"), 0)
        self.assertFalse(self.w.apply_btn.isEnabled())

    def test_running_game_refused(self):
        self.on.append("Paradox Launcher.exe")
        self.w.order_btn.click()
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())
        self.assertIn("실행 중", self.errors[0])
        self.assertEqual(playset(self.db)[0], ("m-a", 1))

    def test_hidden_when_game_has_no_reorder(self):
        with Patch(v3.Victoria3Adapter, "REORDER", False):
            self.w._loaded((self.w.view, [], {}))
            self.assertFalse(self.w.order_btn.isVisible())


if __name__ == "__main__":
    unittest.main()
