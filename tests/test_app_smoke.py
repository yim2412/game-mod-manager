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
        self.art = None

        def question(*a, **k):
            self.questions.append(a[1])
            return self.answer

        self.patches = [
            Patch(window, "game_entries", lambda: self.entries),
            Patch(window.gameart, "load", lambda appid, root=None: self.art),   # 이 PC 의 진짜 Steam 그림에 기대지 않는다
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

    def test_detail_pane_follows_selection(self):
        from core import details
        read = []

        def fake(m):
            read.append(m.id)
            if m.id == "eeee-new":
                raise OSError("없음")
            return details.Detail(notes=[f"내용 {m.id}"])

        body = self.w.detail.body.toPlainText
        self.w.view.ad.details = fake
        self.w.view.infos = {"cccc-ws1": details.Info("하나를 더합니다", ("효과",), 5)}
        self.w.view.updated = {"cccc-ws1": 9}
        self.w.table.selectRow(self.row_of("dddd-ws2"))
        self.w.table.selectRow(self.row_of("cccc-ws1"))          # 지나간 모드는 읽지 않는다
        self.assertIn("하나를 더합니다", body())                   # 써 넣은 설명은 기다리지 않고 바로
        self.wait(lambda: "내용 cccc-ws1" in body())
        self.assertEqual(read, ["cccc-ws1"])
        self.assertIn("업데이트됐습니다", body())
        self.w.search.setText("하나")                             # 표를 다시 그려도 보던 모드 그대로
        self.w.search.setText("")
        self.assertIn("내용 cccc-ws1", body())
        self.w.table.selectRow(self.row_of("eeee-new"))
        self.wait(lambda: "읽지 못했습니다" in body())             # 하나를 못 읽어도 창은 산다
        self.w.detail_btn.setChecked(False)
        self.assertFalse(self.w.detail.isVisible())
        self.w.table.selectRow(self.row_of("dddd-ws2"))
        self.pause()
        self.assertNotIn("dddd-ws2", read)                       # 접어 두면 읽지 않는다
        self.w.detail_btn.setChecked(True)
        self.wait(lambda: "내용 dddd-ws2" in body())
        self.w.table.selectRow(self.row_of("cccc-ws1"))
        self.assertIn("내용 cccc-ws1", body())                    # 한 번 읽은 것은 기다리지 않는다
        self.pause()
        self.assertEqual(self.w.view.detail(self.w.detail.mod).notes, ["내용 cccc-ws1"])
        self.assertEqual(read.count("cccc-ws1"), 1)

    def pause(self):
        """상세를 읽기 시작하는 시간을 넘긴다."""
        end = time.monotonic() + window.DETAIL_WAIT_MS / 1000 * 2
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)

    def test_detail_after_apply_and_game_change(self):
        self.w.table.selectRow(self.row_of("cccc-ws1"))
        self.assertIn("켜짐", self.w.detail.meta.text())
        self.click("cccc-ws1", False)
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())
        self.assertIn("꺼짐", self.w.detail.meta.text())          # 보던 모드 그대로, 새 상태로
        v = self.w.view
        other = SimpleNamespace(game=SimpleNamespace(slug="다른 게임"))
        self.w.view = other                                      # 다른 게임을 보다가 온 것처럼
        self.w._loaded((v, [], {}))
        self.assertIsNone(self.w.detail.mod)

    def test_need_names(self):
        from core import details
        v = self.w.view
        d = details.Detail(needs=[("CCCC-WS1", "제작자 표기"), ("dddd-ws2", "둘"), ("없는-id", "못 찾는 것")])
        v.want["cccc-ws1"], v.want["dddd-ws2"] = True, False
        self.assertEqual(v.need_names(d, {"cccc-ws1": "한글"}),
                         ["한글", "Two (꺼져 있음)", "못 찾는 것 (이 PC의 목록에서 찾지 못함)"])

    def test_detail_changed_while_reading(self):
        import threading
        from core import details
        go = threading.Event()

        def slow(m):
            if m.id == "cccc-ws1":
                go.wait(10)
            return details.Detail(notes=[f"내용 {m.id}"])

        self.w.view.ad.details = slow
        body = self.w.detail.body.toPlainText
        self.w.table.selectRow(self.row_of("cccc-ws1"))
        self.wait(lambda: self.w._detail_call is not None)
        self.w.table.selectRow(self.row_of("dddd-ws2"))
        self.pause()                                             # 앞 모드를 읽는 중이라 이 모드는 아직 못 읽는다
        self.assertIn("읽는 중", body())
        go.set()
        self.wait(lambda: "내용 dddd-ws2" in body())              # 늦게 끝난 앞 모드의 내용이 섞이지 않는다
        self.assertNotIn("내용 cccc-ws1", body())

    def test_detail_pane_open_state_remembered(self):
        self.w.detail_btn.setChecked(False)
        self.w._save_geometry()
        w2 = window.MainWindow()
        try:
            self.assertFalse(w2.detail_btn.isChecked())
            self.w.detail_btn.setChecked(True)
            self.w._save_geometry()
            w2._restore_detail_pane()
            self.assertTrue(w2.detail_btn.isChecked())
            self.w._geometry_file().write_text('{"detail": {"sizes": "x", "open": false}}', encoding="utf-8")
            w2._restore_detail_pane()                            # 깨진 기록은 무시한다
            self.assertTrue(w2.detail_btn.isChecked())
        finally:
            w2.runner.wait()
            w2.close()

    def test_names_shown_without_color_codes(self):
        self.assertEqual(model.shown_name("[COLOR:Gold]자원[ENDCOLOR] 2 [1.15]"), "자원 2 [1.15]")
        self.assertEqual(model.shown_name("[ICON_X]"), "[ICON_X]")

    def test_new_warnings_shown_before_apply(self):
        from share_ui import ShareDialog
        m = next(m for m in self.w.view.mods if m.extra.get("enabled") is not True)
        with Patch(self.w.view, "warnings", lambda p=None: [(m, f"이유{i}") for i in range(7)]), \
                Patch(QMessageBox, "exec", lambda box: (self.asked.append((box.text(), box.detailedText())),
                                                        QMessageBox.StandardButton.Cancel)[1]):
            self.w.view.set(m.id, True)
            self.w._apply()
            text, detail = self.asked[-1]
            self.assertIn("이유4", text)
            self.assertNotIn("이유5", text)                  # 많으면 창이 화면보다 길어진다
            self.assertIn("2개 더", text)
            self.assertIn("이유6", detail)
            self.w.view.discard()
            d = ShareDialog(self.w.view, code=self.w.view.share_code())
            self.assertNotIn("주의", d.summary.text())        # 바뀔 것이 없으면 주의도 없다
            on = next(x for x in self.w.view.mods if x.extra.get("enabled") and x.workshop_id)
            on.extra["enabled"] = False                       # 코드에는 켜짐, 지금은 꺼짐 → 켤 것이 생긴다
            d.check()
            self.assertIn("주의 7개", d.summary.text())
            self.assertTrue(any("이유6" in d.list.item(i).text() for i in range(d.list.count())))
            d.close()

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
        self.assertIn("게임에서 꺼짐", self.w.table.item(r, window.COL_NOTE).text())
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

    # ---------- 종류 ----------
    def kind_items(self):
        return [self.w.kind.itemText(i) for i in range(self.w.kind.count())]

    def pick_kind(self, name):
        self.w.kind.setCurrentIndex(self.w.kind.findData(name))

    def test_kind_column_filter_and_counts(self):
        self.assertEqual(self.kind_items(), ["전체", "시나리오·게임 모드 (1)", "확장팩 (1)", "기타 (4)"])
        r = self.row_of("AAAA-DLC")
        self.assertEqual(self.w.table.item(r, window.COL_KIND).text(), "확장팩")
        self.assertIn("자동으로", self.w.table.item(r, window.COL_KIND).toolTip())
        self.assertFalse(self.w.kind_on_btn.isEnabled() or self.w.kind_off_btn.isEnabled())   # 전체에서는 한꺼번에 못 바꾼다
        self.w._set_shown(False)
        self.assertFalse(self.w.view.dirty())
        self.pick_kind("기타")
        self.assertEqual(self.w.table.rowCount(), 4)
        self.assertTrue(self.w.kind_on_btn.isEnabled() and self.w.kind_off_btn.isEnabled())
        self.w.search.setText("없는 이름")
        self.assertFalse(self.w.kind_on_btn.isEnabled())

    def test_set_kind_by_menu_saves_and_can_go_back(self):
        self.click("cccc-ws1", False)
        menu = self.w._kind_menu(["cccc-ws1", "dddd-ws2"])
        sub, back = menu.actions()
        self.assertIn("2개", sub.text())
        self.assertFalse(back.isEnabled())
        self.assertEqual([a.text() for a in sub.menu().actions() if a.isChecked()], ["기타"])
        next(a for a in sub.menu().actions() if a.text() == "불가사의").trigger()
        self.assertIn("불가사의 (2)", self.kind_items())
        self.assertTrue(self.w.view.dirty())                               # 체크해 둔 것은 그대로다
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)            # 게임 파일은 안 바뀐다
        self.pick_kind("불가사의")
        self.assertEqual(self.w.table.rowCount(), 2)
        self.assertIn("직접", self.w.table.item(0, window.COL_KIND).toolTip())
        self.w.reload_btn.click()
        self.wait(lambda: not self.w.runner.busy())
        self.assertEqual((self.w.kind.currentData(), self.w.table.rowCount()), ("불가사의", 2))   # 다시 불러와도 남는다
        back = self.w._kind_menu(["cccc-ws1", "dddd-ws2"]).actions()[1]
        self.assertTrue(back.isEnabled())
        back.trigger()
        self.assertNotIn("불가사의 (2)", self.kind_items())
        self.assertEqual((self.w.kind.currentIndex(), self.w.table.rowCount()), (0, 6))          # 없어진 종류면 전체로

    def test_right_click_menu_uses_selected_rows(self):
        from PySide6.QtCore import QPoint
        seen = []
        with Patch(self.w, "_kind_menu", lambda ids: (seen.append(ids), SimpleNamespace(exec=lambda pos: None))[1]):
            self.w.table.clearSelection()
            self.w.table.customContextMenuRequested.emit(QPoint(5, 5))     # 고른 줄이 없으면 안 뜬다
            self.assertEqual(seen, [])
            self.w.table.selectRow(self.row_of("dddd-ws2"))
            self.w.table.customContextMenuRequested.emit(QPoint(5, 5))
        self.assertEqual(seen, [["dddd-ws2"]])

    def test_bulk_touches_only_shown_rows_then_apply(self):
        self.w.view.set_kind(["cccc-ws1", "dddd-ws2", "ffff-ws2b"], "불가사의")
        self.w._fill_kinds()
        self.pick_kind("불가사의")
        self.w.search.setText("222")                                       # cccc-ws1 은 가려진다
        self.assertIn("2개", self.w.kind_off_btn.toolTip())
        self.w.kind_off_btn.click()
        self.assertEqual({m.id for m in self.w.view.pending()[1]}, {"ffff-ws2b"})
        self.w.search.setText("")
        self.w.kind_on_btn.click()
        self.assertEqual([[m.id for m in x] for x in self.w.view.pending()], [["dddd-ws2"], []])
        self.assertEqual(group_rows(self.db, 1)["dddd-ws2"], 1)            # 적용 전에는 그대로
        self.w._apply()
        self.wait(lambda: not self.w.runner.busy())
        self.assertEqual(group_rows(self.db, 1)["dddd-ws2"], 0)
        self.assertEqual(self.errors, [])

    def test_bulk_off_skips_mods_that_cannot_be_off(self):
        with Patch(type(self.w.view.ad), "ALWAYS_ON", frozenset({"AAAA-DLC"})):
            self.assertEqual(self.w.view.set_many(["AAAA-DLC", "cccc-ws1", "eeee-new"], False), 1)
            self.assertTrue(self.w.view.want["AAAA-DLC"])
            self.w.view.discard()
            self.assertEqual(self.w.view.set_many(["AAAA-DLC", "eeee-new"], True), 1)

    def test_kind_choice_resets_for_another_game(self):
        self.pick_kind("기타")
        other = self.game.__class__(appid="1", slug="test-civ2", config_files=[self.db], save_dirs=[])
        self.entries[1].game = other
        with Patch(model.adapters, "REGISTRY", {**model.adapters.REGISTRY, "test-civ2": type(self.w.view.ad)}):
            self.w.games.setCurrentRow(1)
            self.wait(lambda: not self.w.runner.busy())
        self.assertEqual(self.w.kind.currentIndex(), 0)
        self.assertEqual(self.w.table.rowCount(), 6)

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

    # ---------- 공유 코드 ----------
    def sender_code(self, extra_missing="777"):
        """보내는 사람: ffff-ws2b 는 끄고, 이 PC 에 없는 창작마당 모드 하나를 켜 둔 상태."""
        from core import share
        from core.adapter import Mod
        mods = [Mod(m.id, m.title, m.source, m.path, m.workshop_id, dict(m.extra)) for m in self.w.view.mods]
        for m in mods:
            if m.id == "ffff-ws2b":
                m.extra["enabled"] = False
        mods.append(Mod("zz-far", "멀리", "workshop", Path("x"), extra_missing, {"enabled": True}))
        return share.encode(self.game.slug, mods)

    def test_copy_share_code_to_clipboard(self):
        from core import share
        self.w.copy_code_btn.click()
        code = QApplication.clipboard().text()
        self.assertTrue(code.startswith(f"GMM1-{self.game.slug}."))
        self.assertFalse(share.plan(share.decode(code), self.game.slug, self.w.view.mods).changes())   # 내 상태 그대로
        self.assertIn("복사했습니다", self.w.statusBar().currentMessage())

    def test_put_code_blocked_while_checks_pending(self):
        self.assertTrue(self.w.put_code_btn.isEnabled())
        self.click("dddd-ws2", True)
        self.assertFalse(self.w.put_code_btn.isEnabled())                  # 적용 안 한 체크가 말없이 사라지지 않게
        self.w._discard()
        self.assertTrue(self.w.put_code_btn.isEnabled())

    def test_share_dialog_get_missing_then_apply(self):
        import share_ui
        calls = []

        def fake_subscribe(appid, ids, on_event):
            calls.append((appid, list(ids)))
            for w in ids:
                on_event({"id": w, "event": "subscribed"})
                on_event({"id": w, "event": "progress", "got": 5, "total": 10})
            return {w: "installed" for w in ids}

        d = share_ui.ShareDialog(self.w.view, {}, self.w, subscribe=fake_subscribe)
        d.code.setPlainText("이거 넣어 봐 " + self.sender_code())
        d.check()
        self.assertIn("끄기 1개", d.summary.text())
        self.assertIn("없는 모드 1개", d.summary.text())
        self.assertEqual(d.get_btn.text(), "없는 모드 받기 (1개)")
        self.assertTrue(d.apply_btn.isEnabled())
        d.get_missing()
        self.assertTrue(any("구독" in q for q in self.questions))         # 계정에 남는 일이라 먼저 묻는다
        self.wait(lambda: not d.busy() and "받음 1개" in d.summary.text())
        self.assertEqual(calls, [(self.game.appid, ["777"])])
        self.assertIn("(받음)", " ".join(d.list.item(i).text() for i in range(d.list.count())))
        d.apply()
        self.wait(lambda: not d.busy() and d.applied is not None)
        self.assertFalse({m.id: m.extra["enabled"] for m in self.w.view.ad.list_mods()}["ffff-ws2b"])
        d.close()

    def test_share_dialog_refuses_without_yes_and_on_bad_code(self):
        import share_ui
        d = share_ui.ShareDialog(self.w.view, {}, self.w, subscribe=lambda *a: self.fail("묻고 아니라면 구독하면 안 된다"))
        d.code.setPlainText("아무 글")
        d.check()
        self.assertIn("찾지 못했습니다", d.summary.text())
        self.assertFalse(d.apply_btn.isEnabled() or d.get_btn.isEnabled())
        d.code.setPlainText(self.sender_code())
        d.check()
        self.answer = QMessageBox.StandardButton.No
        d.get_missing()
        self.assertFalse(d.busy())
        before = group_rows(self.db, 1)
        d.apply()
        self.assertFalse(d.busy())
        self.assertEqual(group_rows(self.db, 1), before)                   # 아니라고 하면 쓰지 않는다
        d.close()

    def test_share_dialog_steam_failure_offers_pages(self):
        import share_ui
        from core import steamugc
        from PySide6.QtGui import QDesktopServices
        opened = []

        def fail(*a):
            raise steamugc.SteamError("Steam 에 연결하지 못했습니다.")

        d = share_ui.ShareDialog(self.w.view, {}, self.w, subscribe=fail)
        d.code.setPlainText(self.sender_code())
        d.check()
        with Patch(QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString()))):
            d.get_missing()
            self.wait(lambda: not d.busy() and "Steam 에 연결하지" in d.summary.text())
        self.assertEqual(opened, ["https://steamcommunity.com/sharedfiles/filedetails/?id=777"])
        d.close()

    def test_share_dialog_texts_progress_and_partial_failure(self):
        import threading
        import share_ui
        from core import share
        gate = threading.Event()

        def slow(appid, ids, on_event):
            gate.wait(5)
            return {w: "stalled" for w in ids}

        d = share_ui.ShareDialog(self.w.view, {}, self.w, subscribe=slow)
        d.code.setPlainText(share.encode(self.game.slug, self.w.view.mods))
        d.check()
        self.assertIn("이미 코드와 같습니다", d.summary.text())
        self.assertFalse(d.apply_btn.isEnabled())
        d.code.setPlainText(self.sender_code())
        d.check()
        self.assertIn("다시 [코드 확인]", d.summary.text())                 # 받은 뒤 할 일을 알려 준다
        self.assertTrue(d.get_btn.isEnabled())
        for ev, want in [({"id": "777", "event": "subscribed"}, "구독함"),
                         ({"id": "777", "event": "progress", "got": 3, "total": 4}, "받는 중 75%"),
                         ({"id": "777", "event": "progress", "got": 0, "total": 0}, "받는 중 75%"),   # 크기 모름은 그대로
                         ({"id": "777", "event": "installed"}, "받음"),
                         ({"id": "777", "event": "stalled"}, "못 받음")]:
            d._on_event(ev)
            self.assertEqual(d.got["777"], want)
        self.assertIn("(못 받음)", d.list.item(d.list.count() - 1).text())
        self.answer = QMessageBox.StandardButton.Yes
        d.got.clear()
        from PySide6.QtGui import QDesktopServices
        opened = []
        with Patch(QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString()))):
            d.show()
            d.get_missing()
            self.assertTrue(d.busy())
            d.close()
            self.assertTrue(d.isVisible())                                 # 받는 중에는 닫히지 않는다
            self.assertFalse(d.close_btn.isEnabled())
            gate.set()
            self.wait(lambda: not d.busy() and "못 받음 1개" in d.summary.text())
        self.assertIn("직접 구독", d.summary.text())
        self.assertEqual(len(opened), 1)                                    # 못 받은 모드의 페이지를 연다
        d.close()

    def test_log_tab_paints_failures_red(self):
        import theme
        journal.record("write_state", "test-civ", ok=False, reason="t", error="막힘")
        journal.record("backup", "test-civ", reason="t2")
        self.w._refresh_side_tabs()
        colors = {self.w.ltable.item(r, 3).text(): self.w.ltable.item(r, 3).foreground().color().name()
                  for r in range(self.w.ltable.rowCount())}
        self.assertEqual(colors["실패: 막힘"], theme.BAD)
        self.assertNotEqual(colors["성공"], theme.BAD)

    # ---------- 창 크기 기억 · 게임별 테마 ----------
    def test_window_size_default_then_remembered(self):
        from core import settings
        from PySide6.QtCore import QRect

        class Screen:
            def __init__(s, w, h):
                s.r = QRect(0, 0, w, h)

            def availableGeometry(s):
                return s.r

        self.assertEqual(window._fit_screen((1600, 900), Screen(2560, 1400)), (1600, 900))   # 큰 화면은 그대로
        self.assertEqual(window._fit_screen((1600, 900), Screen(1366, 728)), (1229, 655))    # 노트북은 화면의 90%
        self.assertEqual(window._fit_screen((1600, 900), Screen(800, 500)), settings.WINDOW_MIN)   # 최소보다는 작게 안 잡는다
        self.assertEqual((self.w.minimumWidth(), self.w.minimumHeight()), settings.WINDOW_MIN)
        self.w.resize(300, 200)                                                     # 최소보다 작게 줄이려 해도
        self.assertEqual((self.w.width(), self.w.height()), settings.WINDOW_MIN)
        self.assertFalse(self.w._geometry_file().exists())
        w2 = window.MainWindow()
        self.assertEqual((w2.width(), w2.height()), window._fit_screen(settings.WINDOW_DEFAULT))   # 처음은 기본 크기
        w2.resize(700, 460)                                                         # 기본과 다른 크기
        w2.show()
        self.wait(lambda: not w2.runner.busy())                                     # 불러오는 중엔 닫기를 미룬다(안전장치)
        kept = (w2.width(), w2.height())                                            # 최소 폭·가상 화면에 맞춰진 실제 크기
        self.assertNotEqual(kept, window._fit_screen(settings.WINDOW_DEFAULT))
        w2.close()
        self.assertTrue(w2._geometry_file().exists())                               # 끌 때 남긴다
        w3 = window.MainWindow()
        # 가상 화면은 800x800 이고 창 최소 폭이 878 이라 폭은 화면에 맞춰 줄어든다(실제 화면에선 없는 일) — 높이로 잰다
        self.assertEqual(w3.height(), kept[1])                                      # 다음에 그 크기로
        w3.runner.wait()
        w3._upd = None
        w3._geometry_file().write_text("{깨짐", encoding="utf-8")
        w4 = window.MainWindow()
        self.assertEqual((w4.width(), w4.height()), window._fit_screen(settings.WINDOW_DEFAULT))   # 깨지면 기본 크기
        for w in (w2, w3, w4):
            w.runner.wait()

    def test_game_theme_follows_selected_game(self):
        import theme
        self.assertIn(theme.game_color(self.game.slug), self.w.styleSheet())         # 지금 게임의 색이 창에
        civ = theme.palette("civ6")
        self.assertEqual(civ["accent"], theme.GAME_COLORS["civ6"])
        self.w._theme_slug = None
        self.w.entry.game.slug = "civ6"                                              # 가짜 게임을 문명 6 으로 보이게
        try:
            self.w.reload()
            self.wait(lambda: not self.w.runner.busy())
            self.assertIn(civ["accent"], self.w.styleSheet())
            self.assertIn(civ["check"], self.w.styleSheet())
        finally:
            self.w.entry.game.slug = "test-civ"

    def test_banner_uses_game_art_when_present(self):
        import gameart
        from PySide6.QtGui import QColor, QImage
        hero = QImage(400, 120, QImage.Format.Format_ARGB32)
        hero.fill(QColor("#2a6f6a"))
        logo = QImage(200, 60, QImage.Format.Format_ARGB32)
        logo.fill(QColor("#ffffff"))
        self.assertIsNone(self.w.banner.art)                                         # 그림이 없으면 색 테마만
        left0 = self.w.banner.layout().contentsMargins().left()
        self.art = gameart.Art(hero, logo, "#3aa597")
        self.w._theme_slug = None
        self.w.reload()
        self.wait(lambda: not self.w.runner.busy())
        self.assertIs(self.w.banner.art, self.art)
        self.assertIn("#3aa597", self.w.styleSheet())                                # 그림에서 뽑은 색이 테마로
        self.assertIn("#3aa597", self.w.title.styleSheet())
        self.assertGreater(self.w.banner.layout().contentsMargins().left(), left0)   # 로고 자리만큼 비운다
        shot = self.w.banner.grab().toImage()                                       # 그림 그리기가 죽지 않고
        logo_spot = shot.pixelColor(30, shot.height() // 2)                         # 왼쪽 로고 자리에 흰 로고가 그려졌다
        self.assertGreater(logo_spot.lightness(), 200)
        self.assertLess(shot.pixelColor(shot.width() - 5, 5).lightness(), 200)      # 로고 밖은 어두운 그림
        self.art = None
        self.w._theme_slug = None
        self.w.reload()
        self.wait(lambda: not self.w.runner.busy())
        self.assertIsNone(self.w.banner.art)
        self.assertEqual(self.w.banner.layout().contentsMargins().left(), left0)

    # ---------- 새 버전 확인 ----------
    def test_update_button_only_when_newer(self):
        import updatecheck as uc
        from PySide6.QtGui import QDesktopServices
        self.assertFalse(self.w.update_btn.isVisibleTo(self.w))
        for r in (uc.Result(uc.UNKNOWN), uc.Result(uc.LATEST, "v0.3.0")):
            self.w.start_update_check(lambda r=r: r)
            self.wait(lambda: not self.w._upd.isRunning())
            self.app.processEvents()
            self.assertFalse(self.w.update_btn.isVisibleTo(self.w))
        self.assertEqual(self.asked, [])                                    # 켤 때는 아무 창도 안 띄운다
        new = uc.Result(uc.NEWER, "v9.0.0", "https://github.com/yim2412/game-mod-manager/releases/tag/v9.0.0")
        self.w.start_update_check(lambda: new)
        self.wait(lambda: self.w.update_btn.isVisibleTo(self.w))
        self.assertEqual(self.w.update_btn.text(), "새 버전 v9.0.0 받기")
        opened = []
        with Patch(QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString()))):
            self.w.update_btn.click()
        self.assertEqual(opened, [new.url])

    def test_manual_update_check_answers(self):
        import updatecheck as uc
        from PySide6.QtGui import QDesktopServices
        for r, word in [(uc.Result(uc.LATEST, "v0.3.0"), "최신 버전"), (uc.Result(uc.UNKNOWN), "확인하지 못했습니다")]:
            self.w.start_update_check(lambda r=r: r, force=True)
            self.wait(lambda: not self.w._upd.isRunning() and any(word in x for x in self.asked))
        opened = []
        with Patch(QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString()))):
            self.w.start_update_check(lambda: uc.Result(uc.NEWER, "v9.0.0", uc.RELEASES_URL), force=True)
            self.wait(lambda: opened != [])
        self.assertTrue(any("v9.0.0" in q or "새 버전" in q for q in self.questions))

        def boom():
            raise RuntimeError("스레드 안 예외")
        self.w.start_update_check(boom, force=True)                         # 예외도 조용히 '모름'
        self.wait(lambda: not self.w._upd.isRunning() and sum("확인하지 못했습니다" in x for x in self.asked) == 2)

    # ---------- 프리셋 ----------
    def test_preset_dialog_save_copy_apply_delete(self):
        import preset_ui
        from core import presets
        from PySide6.QtWidgets import QInputDialog
        opened = []

        class FakeShare:
            def __init__(s, view, names, parent, code=None, title=None):
                opened.append((code, title))
                s.applied = "백업"

            def exec(s):
                return 0

        d = preset_ui.PresetDialog(self.w.view, {}, self.w, share_dialog=FakeShare)
        self.assertIn("저장한 프리셋이 없습니다", d.status.text())
        self.assertFalse(d.apply_btn.isEnabled())
        with Patch(QInputDialog, "getText", staticmethod(lambda *a, **k: ("내 구성", True))):
            d.save_current()
        self.assertEqual(d.table.rowCount(), 1)
        self.assertEqual(d.table.item(0, 0).text(), "내 구성")
        self.assertTrue(d.apply_btn.isEnabled())                            # 저장한 것이 골라져 있다
        saved = presets.get(self.game.slug, "내 구성").code
        self.assertEqual(saved, self.w.view.share_code())
        QApplication.clipboard().setText("이전 내용")                     # 같은 코드가 남아 있으면 복사를 안 해도 통과한다
        d.copy_code()
        self.assertEqual(QApplication.clipboard().text(), saved)
        self.assertIn("복사했습니다", d.status.text())
        d.apply()
        self.assertEqual(opened, [(saved, "프리셋 적용 · 내 구성")])         # 적용은 코드 넣기 창을 채워 연다
        self.assertTrue(d.applied)
        # 같은 이름으로 다시 저장: 묻고, 아니라면 그대로
        self.answer = QMessageBox.StandardButton.No
        with Patch(QInputDialog, "getText", staticmethod(lambda *a, **k: ("내 구성", True))), \
                Patch(self.w.view, "share_code", lambda: self.sender_code()):
            d.save_current()
        self.assertTrue(any("덮어쓸까요" in q or "이미 있습니다" in q for q in self.questions))
        self.assertEqual(presets.get(self.game.slug, "내 구성").code, saved)
        d.delete()                                                          # 아니라고 하면 안 지운다
        self.assertEqual(d.table.rowCount(), 1)
        self.answer = QMessageBox.StandardButton.Yes
        d.delete()
        self.assertEqual(d.table.rowCount(), 0)
        self.assertEqual(presets.load(self.game.slug), [])
        d.close()

    def test_preset_add_from_code_and_guards(self):
        import preset_ui
        from core import presets
        from PySide6.QtWidgets import QInputDialog
        d = preset_ui.PresetDialog(self.w.view, {}, self.w, share_dialog=lambda *a, **k: self.fail("열면 안 된다"))
        for text, word in [("아무 글", "찾지 못했습니다"), (self.sender_code().replace(self.game.slug, "other-game"), "다른 게임")]:
            with Patch(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: (text, True))), \
                    Patch(QInputDialog, "getText", staticmethod(lambda *a, **k: self.fail("거절할 코드에 이름을 묻는다"))):
                d.add_from_code()
            self.assertIn(word, d.status.text())
        self.assertEqual(presets.load(self.game.slug), [])
        with Patch(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: (self.sender_code(), True))), \
                Patch(QInputDialog, "getText", staticmethod(lambda *a, **k: ("친구 것", True))):
            d.add_from_code()
        self.assertEqual([p.name for p in presets.load(self.game.slug)], ["친구 것"])
        with Patch(QInputDialog, "getText", staticmethod(lambda *a, **k: ("", True))):
            d.save_current()
        self.assertIn("이름을 적어", d.status.text())                       # 빈 이름은 사람 말로 거절
        with Patch(QInputDialog, "getText", staticmethod(lambda *a, **k: ("취소함", False))):
            d.save_current()
        self.assertIsNone(presets.get(self.game.slug, "취소함"))
        self.click("dddd-ws2", True)                                        # 체크만 하고 적용 안 함
        d.table.selectRow(0)
        d.apply()
        self.assertIn("먼저 적용하거나 되돌려", d.status.text())
        d.close()

    def test_preset_button_reloads_only_after_apply(self):
        import preset_ui
        calls = []

        class FakePreset:
            def __init__(s, *a, **k):
                s.applied = bool(calls)

            def exec(s):
                calls.append(1)

        with Patch(preset_ui, "PresetDialog", FakePreset), Patch(self.w, "reload", lambda: calls.append("reload")):
            self.w.preset_btn.click()
            self.assertEqual(calls, [1])                                    # 적용 안 했으면 다시 불러오지 않는다
            self.w.preset_btn.click()
        self.assertEqual(calls, [1, 1, "reload"])

    def test_side_tables_show_full_time(self):
        # 옛 판은 "2026-11-29 …" 로 잘려 몇 시인지 안 보였다(테마 시안을 찍다 발견)
        journal.record("backup", "test-civ", reason="t")
        self.w._refresh_side_tabs()
        t = self.w.ltable
        text = t.item(0, 0).text()
        self.assertGreaterEqual(t.columnWidth(0), t.fontMetrics().horizontalAdvance(text))

    def test_put_code_does_nothing_while_checks_pending(self):
        import share_ui
        self.click("dddd-ws2", True)
        with Patch(share_ui.ShareDialog, "__init__", lambda *a, **k: self.fail("적용 안 한 체크가 있으면 창을 열지 않는다")):
            self.w.put_share_code()                                        # 버튼이 꺼져 있어도 안쪽에서 한 번 더 막는다

    def test_content_translation_is_not_on_screen(self):
        # 사용자가 원한 것은 이름 번역이라 '번역' 칸·[번역…] 버튼은 화면에서 뺐다(2026-11-29)
        headers = [self.w.table.horizontalHeaderItem(c).text() for c in range(self.w.table.columnCount())]
        self.assertNotIn("번역", headers)
        self.assertFalse(hasattr(self.w, "translate_btn"))

    def test_names_button_opens_dialog_then_reloads(self):
        import translation
        import translate_ui
        self.assertTrue(self.w.names_btn.isEnabled())
        opened = []
        with Patch(translate_ui.TranslateDialog, "__init__", lambda s, job, parent=None: opened.append(job.title)), \
                Patch(translate_ui.TranslateDialog, "exec", lambda s: 0):
            self.w.translate_names()
        self.assertEqual(opened, ["모드 이름"])                       # 가짜 모드 이름 6개 중 번역할 것이 있다
        self.wait(lambda: not self.w.runner.busy())                # 닫은 뒤 다시 불러온다
        with Patch(translation, "NamesJob", lambda game, mods: SimpleNamespace(plan=SimpleNamespace(items=[]))):
            self.w.translate_names()
        self.assertIn("번역할 모드 이름이 없습니다", self.asked[-1])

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
