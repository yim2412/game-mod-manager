"""창을 화면 없이(offscreen) 띄워 고르기 → 체크 → 적용 → 결과까지 돌린다. 마우스 자동화는 쓰지 않는다(위젯 값을 직접 바꾼다).

확인 창(QMessageBox)은 막지 않으면 테스트가 영원히 기다린다 → 대답을 미리 정해 둔다.
"""

import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:  # 표준 라이브러리만 있는 환경에서는 건너뛴다(.venv 에는 있다)
    QApplication = None

if QApplication is not None:
    import model  # noqa: E402
    import window  # noqa: E402
    from core import journal  # noqa: E402
    from test_civ6 import Civ6Base, group_rows  # noqa: E402
    from test_safety import Patch  # noqa: E402
else:
    Civ6Base = unittest.TestCase


@unittest.skipIf(QApplication is None, "PySide6 없음")
class WindowSmoke(Civ6Base):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.asked = []
        self.errors = []
        self.entries = [model.GameEntry(self.game, "가짜 문명", True, True),
                        model.GameEntry(self.game, "둘째", True, True),
                        model.GameEntry(self.game, "설정 없음", True, False)]
        self.answer = QMessageBox.StandardButton.Yes
        self.questions = []

        def question(*a, **k):
            self.questions.append(a[1])
            return self.answer

        self.patches = [
            Patch(window, "game_entries", lambda: self.entries),
            Patch(QMessageBox, "exec", lambda box: (self.asked.append(box.text()), QMessageBox.StandardButton.Ok)[1]),
            Patch(QMessageBox, "question", staticmethod(question)),
            Patch(QMessageBox, "information", staticmethod(lambda *a, **k: self.asked.append(a[2]))),
        ]
        for p in self.patches:
            p.__enter__()
        self.w = window.MainWindow()
        self.w._show_error = lambda title, e, tb: self.errors.append(model.human_error(e))
        self.w.show()
        self.wait(lambda: self.w.view is not None)

    def tearDown(self):
        self.w.runner.wait()
        self.w.close()
        for p in reversed(self.patches):
            p.__exit__()
        super().tearDown()

    def wait(self, cond, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if cond():
                return
            time.sleep(0.02)
        self.fail("시간 안에 끝나지 않았다")

    def row_of(self, mod_id):
        for r in range(self.w.table.rowCount()):
            if self.w.table.item(r, 0).data(window.ROLE_ID) == mod_id:
                return r
        return None

    def click(self, mod_id, on):
        self.w.table.item(self.row_of(mod_id), 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def test_loads_all_mods_and_nothing_pending(self):
        self.assertEqual(self.w.table.rowCount(), 6)
        self.assertFalse(self.w.apply_btn.isEnabled())
        self.assertTrue(self.w.table.isColumnHidden(1))  # 문명 6은 순서 칸이 없다

    def test_check_then_apply_writes_file(self):
        self.click("cccc-ws1", False)
        self.assertIn("끄기 1", self.w.pending_label.text())
        self.assertTrue(self.w.apply_btn.isEnabled())
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)  # 체크만으로는 안 바뀐다
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 1)
        self.assertEqual(self.errors, [])
        self.assertIn("바꿉니다", self.asked[0])          # 확인 창을 먼저 띄웠다
        self.assertIn("바꾼 것 없음", self.w.pending_label.text())
        self.assertEqual(journal.recent("test-civ", 1)[0]["action"], "write_state")
        self.assertEqual(self.w.btable.rowCount(), 1)    # 백업 탭이 새로 고쳐졌다
        self.assertGreater(self.w.ltable.rowCount(), 0)

    def test_cancel_in_confirm_writes_nothing(self):
        self.click("cccc-ws1", False)
        with Patch(QMessageBox, "exec", lambda box: QMessageBox.StandardButton.Cancel):
            self.w._apply()
        self.app.processEvents()
        self.assertFalse(self.w.runner.busy())
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)

    def test_no_record_shows_as_off_like_the_game(self):
        r = self.row_of("eeee-new")
        self.assertEqual(self.w.table.item(r, 0).checkState(), Qt.CheckState.Unchecked)
        self.assertIn("기록 없음", self.w.table.item(r, 0).toolTip())
        self.assertIn("게임에서 꺼짐", self.w.table.item(r, 5).text())
        self.click("eeee-new", True)
        self.assertEqual(self.w.table.item(r, 0).toolTip(), "")
        self.click("eeee-new", False)
        self.assertEqual(self.w.table.item(r, 0).checkState(), Qt.CheckState.Unchecked)
        self.assertFalse(self.w.apply_btn.isEnabled())

    def test_running_game_shows_message_and_writes_nothing(self):
        self.on = ["CivilizationVI.exe"]
        self.click("cccc-ws1", False)
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)
        self.assertEqual(len(self.errors), 1)
        self.assertIn("실행 중", self.errors[0])

    def test_search_and_filter(self):
        self.w.search.setText("하나")
        self.assertEqual(self.w.table.rowCount(), 1)
        self.w.search.setText("222")                     # 창작마당 번호로
        self.assertEqual(self.w.table.rowCount(), 2)
        self.w.search.setText("")
        self.w.filter.setCurrentText("기록 없음")
        self.assertEqual(self.w.table.rowCount(), 1)
        self.w.filter.setCurrentText("꺼짐")
        self.assertEqual(self.w.table.rowCount(), 3)  # 기록 없음도 꺼짐으로 보인다

    def test_restore_from_backup_tab(self):
        self.click("cccc-ws1", False)
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())
        self.w.btable.selectRow(0)
        self.w._restore()
        self.wait(lambda: not self.w.runner.busy() and self.w.view is not None)
        self.wait(lambda: not self.w.runner.busy())
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)
        self.assertEqual(self.errors, [])

    def test_close_while_busy_waits_then_closes(self):
        self.click("cccc-ws1", False)
        self.w._apply()
        self.assertTrue(self.w.runner.busy())
        self.w.close()                                   # 쓰는 중에는 닫히지 않는다
        self.assertTrue(self.w.isVisible())
        self.wait(lambda: not self.w.runner.busy())
        self.app.processEvents()
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 1)
        self.assertFalse(self.w.isVisible())             # 끝나자 미뤄 둔 닫기를 했다

    def test_game_list_labels_and_first_pick(self):
        self.assertEqual(self.w.games.count(), 3)
        self.assertIn("설정 파일 없음", self.w.games.item(2).text())
        self.assertFalse(self.w.games.item(2).flags() & Qt.ItemFlag.ItemIsEnabled)
        self.assertEqual(self.w.games.currentRow(), 0)

    def test_first_game_disabled_is_not_auto_picked(self):
        self.entries = [self.entries[2]]
        w = window.MainWindow()
        try:
            self.app.processEvents()
            self.assertEqual(w.games.currentRow(), -1)
            self.assertIsNone(w.view)
        finally:
            w.runner.wait()
            w.deleteLater()

    def test_switching_game_with_changes_asks(self):
        self.click("cccc-ws1", False)
        self.answer = QMessageBox.StandardButton.No
        self.w.games.setCurrentRow(1)
        self.assertEqual(self.w.games.currentRow(), 0)   # 버리지 않겠다 → 원래 게임에 머문다
        self.assertTrue(self.w.view.dirty())
        self.answer = QMessageBox.StandardButton.Yes
        self.w.games.setCurrentRow(1)
        self.wait(lambda: not self.w.runner.busy())
        self.assertEqual(self.w.title.text(), "둘째")
        self.assertFalse(self.w.view.dirty())
        self.assertEqual(len(self.questions), 2)

    def test_reload_button_with_changes_asks(self):
        self.click("cccc-ws1", False)
        self.answer = QMessageBox.StandardButton.No
        self.w.reload_btn.click()
        self.assertFalse(self.w.runner.busy())
        self.assertTrue(self.w.view.dirty())
        self.answer = QMessageBox.StandardButton.Yes
        self.w.reload_btn.click()
        self.wait(lambda: not self.w.runner.busy())
        self.assertFalse(self.w.view.dirty())

    def stale(self):
        self.click("cccc-ws1", False)
        import sqlite3
        c = sqlite3.connect(self.db)
        c.execute("update ModGroupItems set Disabled=1 where ModRowId=1 and ModGroupRowId=1")
        c.commit()
        c.close()
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())

    def test_stale_apply_offers_reload(self):
        self.answer = QMessageBox.StandardButton.Yes
        self.stale()
        self.wait(lambda: not self.w.runner.busy())
        self.assertFalse(self.w.view.dirty())            # 다시 불러왔다
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)
        self.assertEqual(self.errors, [])

    def test_stale_apply_keep_choices_when_declined(self):
        self.answer = QMessageBox.StandardButton.No
        self.stale()
        self.assertTrue(self.w.view.dirty())

    def test_close_with_changes_asks(self):
        self.click("cccc-ws1", False)
        self.answer = QMessageBox.StandardButton.No
        self.w.close()
        self.assertTrue(self.w.isVisible())
        self.answer = QMessageBox.StandardButton.Yes
        self.w.close()
        self.assertFalse(self.w.isVisible())

    def test_title_has_version_and_first_notice_once(self):
        import notice
        import version
        self.assertIn(version.VERSION, self.w.windowTitle())
        n = len(self.asked)
        self.w.show_first_notice()
        self.assertEqual(len(self.asked), n + 1)        # 처음에는 보여 준다
        self.assertTrue(notice.seen())
        self.w.show_first_notice()
        self.assertEqual(len(self.asked), n + 1)        # 확인한 뒤에는 다시 안 뜬다
        self.w.show_about()
        self.assertIn("MIT", self.asked[-1])

    def test_translate_hidden_for_unsupported_game(self):
        self.assertTrue(self.w.table.isColumnHidden(6))           # 문명 6(가짜)은 번역을 아직 지원하지 않는다
        self.assertFalse(self.w.translate_btn.isVisibleTo(self.w))
        self.w.table.selectRow(0)
        self.assertFalse(self.w.translate_btn.isEnabled())

    def test_translate_button_follows_selected_mod_status(self):
        import translation
        import translate_ui
        self.w.tr = {"cccc-ws1": translation.ModTr(translation.NEEDED, "번역 필요(영어)", 3),
                     "dddd-ws2": translation.ModTr(translation.NONE, "필요 없음")}
        self.w.table.selectRow(self.row_of("dddd-ws2"))
        self.assertFalse(self.w.translate_btn.isEnabled())         # 필요 없는 모드는 못 누른다
        self.w.table.selectRow(self.row_of("cccc-ws1"))
        self.assertTrue(self.w.translate_btn.isEnabled())
        opened = []
        with Patch(translation, "Job", lambda game, mod, covered=None: SimpleNamespace(game=game, mod=mod)), \
                Patch(translate_ui.TranslateDialog, "__init__", lambda s, job, parent=None: opened.append(job.mod.id)), \
                Patch(translate_ui.TranslateDialog, "exec", lambda s: 0):
            self.w.translate_selected()
        self.assertEqual(opened, ["cccc-ws1"])
        self.wait(lambda: not self.w.runner.busy())                # 닫은 뒤 다시 불러온다

    def test_korean_names_shown_searchable_with_original_tooltip(self):
        from translate import names
        mem = names.memory(self.game)
        mem.put("dddd-ws2", "Two", "둘째 모드", "fake", "f")
        mem.save()
        self.w.reload()
        self.wait(lambda: not self.w.runner.busy())
        r = self.row_of("dddd-ws2")
        self.assertEqual(self.w.table.item(r, 2).text(), "둘째 모드")
        self.assertEqual(self.w.table.item(r, 2).toolTip(), "원래 이름: Two")
        self.w.search.setText("둘째")                                      # 한국어 이름으로도 찾는다
        self.assertEqual(self.w.table.rowCount(), 1)
        self.w.search.setText("two")                                       # 원래 이름으로도("Two", "Two B")
        self.assertEqual(self.w.table.rowCount(), 2)
        self.assertIsNotNone(self.row_of("dddd-ws2"))

    def test_verify_without_selection_does_nothing(self):
        self.w._verify()
        self.assertFalse(self.w.runner.busy())
        self.assertIn("고른 뒤", self.asked[-1])


if __name__ == "__main__":
    unittest.main()
