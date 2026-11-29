"""프로그램의 화면 없는 논리(apps/gamemgr/model.py). 가짜 문명 6 DB 로 고르기 → 적용 → 다시 불러오기를 잰다."""

import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
import model  # noqa: E402
from core import adapter, backup, catalog, journal, lock, running, safeio  # noqa: E402
from test_civ6 import Civ6Base, group_rows  # noqa: E402
from test_core import Tmp  # noqa: E402


class ViewTest(Civ6Base):
    def setUp(self):
        super().setUp()
        self.v = model.GameView(self.game)
        self.v.load()

    def test_checking_changes_nothing_until_apply(self):
        self.v.set("cccc-ws1", False)
        self.v.set("dddd-ws2", True)
        on, off = self.v.pending()
        self.assertEqual(([m.id for m in on], [m.id for m in off]), (["dddd-ws2"], ["cccc-ws1"]))
        self.assertTrue(self.v.dirty())
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)  # 파일은 그대로
        self.assertIn("켜기: Two", self.v.reason())
        self.assertIn("끄기: 하나", self.v.reason())

    def test_toggle_back_is_not_pending(self):
        self.v.set("cccc-ws1", False)
        self.v.set("cccc-ws1", True)
        self.assertFalse(self.v.dirty())

    def test_unchecking_undecided_stays_undecided(self):
        self.v.set("eeee-new", True)
        self.assertTrue(self.v.dirty())
        self.v.set("eeee-new", False)
        self.assertIsNone(self.v.want["eeee-new"])
        self.assertFalse(self.v.dirty())

    def test_apply_writes_and_reloads(self):
        self.v.set("cccc-ws1", False)
        b = self.v.apply()
        self.assertTrue((b / "manifest.json").exists())
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 1)
        self.assertFalse(self.v.dirty())                                   # 다시 불러와 새 상태가 기준이 됐다
        self.assertIs(next(m for m in self.v.mods if m.id == "cccc-ws1").extra["enabled"], False)
        self.assertIn("프로그램", journal.recent("test-civ", 1)[0]["reason"])

    def test_apply_without_changes_refused(self):
        with self.assertRaises(adapter.AdapterError):
            self.v.apply()
        self.assertEqual(backup.list_backups("test-civ"), [])

    def test_changed_in_game_after_load_is_stale(self):
        self.v.set("cccc-ws1", False)
        c = sqlite3.connect(self.db)
        c.execute("update ModGroupItems set Disabled=1 where ModRowId=1 and ModGroupRowId=1")  # 게임 안에서 DLC 를 껐다
        c.commit()
        c.close()
        with self.assertRaises(adapter.StaleState):
            self.v.apply()
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)
        self.assertTrue(self.v.dirty())  # 고른 것은 남아 있다 — 사용자가 다시 불러올지 정한다

    def test_discard(self):
        self.v.set("cccc-ws1", False)
        self.v.discard()
        self.assertFalse(self.v.dirty())

    def test_unknown_id(self):
        with self.assertRaises(KeyError):
            self.v.set("없는것", True)


class HumanErrorTest(unittest.TestCase):
    def test_messages(self):
        self.assertIn("덮어쓰지 않았습니다", model.human_error(adapter.StaleState("x")))
        self.assertIn("되돌렸습니다", model.human_error(adapter.WriteMismatch("x", Path("B"), True)))
        self.assertIn("다른 프로그램", model.human_error(sqlite3.OperationalError("database is locked")))
        self.assertEqual(model.human_error(running.GameRunning("문명 6 실행 중")), "문명 6 실행 중")
        self.assertEqual(model.human_error(lock.Locked("잠김")), "잠김")
        self.assertEqual(model.human_error(safeio.SafeIOError("잡힘")), "잡힘")
        self.assertIn("접근할 수 없습니다", model.human_error(PermissionError(13, "x", "a.sqlite")))
        self.assertIn("예상하지 못한", model.human_error(ZeroDivisionError("0")))


class EntriesTest(Tmp):
    def test_supported_first_and_names(self):
        db = self.write(self.root / "Mods.sqlite", "x")
        cat = {"games": {
            "1": {"slug": "zzz", "exe": ["z.exe"]},
            "289070": {"slug": "civ6", "exe": ["c.exe"], "config_files": [str(db)]},
            "529340": {"slug": "victoria3", "exe": ["v.exe"], "config_files": [str(self.root / "없음.sqlite")]},
            "2": {"slug": "aaa", "exe": ["a.exe"]},
            "3": {"slug": "bbb", "name": "카탈로그 이름", "exe": ["b.exe"]},
        }}
        es = model.game_entries(cat, names={"1": "Zed Game", "3": "스캔 이름"})
        self.assertEqual([e.game.slug for e in es], ["civ6", "victoria3", "aaa", "zzz", "bbb"])
        self.assertEqual([e.title for e in es], ["문명 6", "빅토리아 3", "aaa", "Zed Game", "카탈로그 이름"])
        self.assertEqual([(e.supported, e.installed) for e in es[:3]], [(True, True), (True, False), (False, False)])

    def test_scanned_names_tolerates_missing_and_broken(self):
        self.assertEqual(model.scanned_names(self.root / "없음.json"), {})
        self.assertEqual(model.scanned_names(self.write(self.root / "b.json", "{망가짐")), {})
        p = self.write(self.root / "g.json", json.dumps({"games": [{"appid": "5", "name": "다섯"}, {"name": "번호없음"}]}))
        self.assertEqual(model.scanned_names(p), {"5": "다섯"})

    def test_broken_entry_does_not_empty_list(self):
        orig = catalog.game

        def flaky(key, cat=None, ph=None):
            if key == "bad":
                raise KeyError("망가진 자리표시자")
            return orig(key, cat, ph)

        catalog.game = flaky
        try:
            es = model.game_entries({"games": {"bad": {"slug": "b"}, "ok": {"slug": "ok", "exe": []}}}, names={})
        finally:
            catalog.game = orig
        self.assertEqual([e.game.slug for e in es], ["ok"])

    def test_backups_and_log_lists(self):
        cfg = self.write(self.root / "c.txt", "c")
        backup.create("test-x", [cfg], "이유")
        bs = model.backups_of("test-x")
        self.assertEqual((bs[0]["reason"], bs[0]["files"], bs[0]["keep"]), ("이유", 1, False))
        backup.create("test-x", [cfg], "멀쩡")
        broken = bs[0]["dir"]
        (broken / "manifest.json").write_text("{깨짐", encoding="utf-8")
        # 하나가 깨져도 목록은 나온다. 깨진 것은 끝에 "못 읽음" 으로
        bs = model.backups_of("test-x")
        self.assertEqual([b["reason"] for b in bs][0], "멀쩡")
        self.assertIn("못 읽음", bs[-1]["reason"])
        self.assertEqual(backup.prune("test-x", keep_n=0), [bs[0]["dir"]])  # 읽지 못하는 것은 지우지 않는다
        self.assertTrue(broken.exists())
        self.assertEqual(model.recent_log("test-x")[0]["action"], "prune")
        import contextlib
        import io
        import gm
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gm.main(["backups", "test-x"])
        self.assertEqual(rc, 1)
        self.assertIn("못 읽음", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
