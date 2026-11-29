"""문명 6 어댑터를 가짜 Mods.sqlite 로 잰다. 표 구조는 진짜(2026-11-29 실측)와 같고, ID·이름은 지어낸 것이다."""

import contextlib
import io
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import adapters  # noqa: E402
from adapters import civ6  # noqa: E402
from core import adapter, backup, catalog, journal, running  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

SCHEMA = """
CREATE TABLE ScannedFiles('ScannedFileRowId' INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, 'Path' TEXT NOT NULL, 'LastWriteTime' INTEGER);
CREATE TABLE Mods('ModRowId' INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, 'ScannedFileRowId' INTEGER, 'ModId' TEXT NOT NULL, 'Version' INTEGER);
CREATE TABLE ModProperties('ModRowId' INTEGER, 'Name' TEXT, 'Value' TEXT);
CREATE TABLE LocalizedText('ModRowId' INTEGER, 'Tag' TEXT, 'Locale' TEXT, 'Text' TEXT);
CREATE TABLE ModGroups('ModGroupRowId' INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, 'Name' TEXT NOT NULL,
  'CanDelete' BOOLEAN DEFAULT 1, 'Selected' BOOLEAN DEFAULT 0, 'SortIndex' INTEGER DEFAULT 100);
CREATE TABLE ModGroupItems('ModGroupRowId' INTEGER NOT NULL, 'ModRowId' INTEGER NOT NULL, 'Disabled' BOOLEAN DEFAULT 0,
  PRIMARY KEY ('ModGroupRowId', 'ModRowId'));
"""
WS = "C:/Program Files (x86)/Steam/steamapps/workshop/content/289070"
# (ModId, 경로, Name 속성, 번역 {locale: text}, 구성 1 Disabled, 구성 2 Disabled)   None = 구성에 항목 없음
MODS = [
    ("AAAA-DLC", "../../../DLC/Expansion1/Expansion1.modinfo", "LOC_EXPANSION1_MOD_TITLE", {}, 0, 0),
    ("bbbb-tut", "../../../Base/Assets/Tutorial.modinfo", "Tutorial", {}, 1, 1),
    ("cccc-ws1", f"{WS}/111/One.modinfo", "LOC_ONE_NAME", {"ko_KR": "하나", "en_US": "One"}, 0, 1),
    ("dddd-ws2", f"{WS}/222/Two.modinfo", "LOC_TWO_NAME", {"en_US": "Two"}, 1, 0),
    ("eeee-new", f"{WS}/333/New.modinfo", "New Thing", {}, None, None),
    ("ffff-ws2b", f"{WS}/222/TwoB.modinfo", "Two B", {}, 0, 0),
]


def make_civ_db(p: Path, selected: int = 1) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p)
    c.executescript(SCHEMA)
    c.execute("insert into ModGroups(Name, Selected) values ('기본', ?)", (int(selected == 1),))
    c.execute("insert into ModGroups(Name, Selected) values ('다른 구성', ?)", (int(selected == 2),))
    for i, (mid, path, name, texts, d1, d2) in enumerate(MODS, 1):
        c.execute("insert into ScannedFiles(Path, LastWriteTime) values (?, 1)", (path,))
        c.execute("insert into Mods(ScannedFileRowId, ModId, Version) values (?, ?, 1)", (i, mid))
        c.execute("insert into ModProperties values (?, 'Name', ?)", (i, name))
        for lc, t in texts.items():
            c.execute("insert into LocalizedText values (?, ?, ?, ?)", (i, name, lc, t))
        for g, d in ((1, d1), (2, d2)):
            if d is not None:
                c.execute("insert into ModGroupItems values (?, ?, ?)", (g, i, d))
    c.commit()
    c.close()
    return p


def group_rows(p: Path, g: int) -> dict:
    c = sqlite3.connect(p)
    try:
        return dict(c.execute("select m.ModId, gi.Disabled from ModGroupItems gi join Mods m using(ModRowId) where gi.ModGroupRowId=?", (g,)))
    finally:
        c.close()


class Civ6Base(Tmp):
    def setUp(self):
        super().setUp()
        self.db = make_civ_db(self.root / "Firaxis" / "Mods.sqlite")
        self.saves = self.root / "Saves"
        self.write(self.saves / "a.Civ6Save", "세이브")
        self.game = catalog.Game(appid="289070", slug="test-civ", exe=["CivilizationVI.exe"],
                                 config_files=[self.db], save_dirs=[self.saves])
        self.ad = civ6.Civ6Adapter(self.game)
        self.on = []
        self._p = Patch(running, "is_running", lambda exes, current=None: [e for e in exes if e in self.on])
        self._p.__enter__()
        self._r = Patch(adapters, "REGISTRY", {**adapters.REGISTRY, "test-civ": civ6.Civ6Adapter})
        self._r.__enter__()

    def tearDown(self):
        self._r.__exit__()
        self._p.__exit__()
        super().tearDown()


class ReadTest(Civ6Base):
    def test_state_is_selected_group_sorted(self):
        s = self.ad.read_state()
        self.assertEqual(s.active, ["AAAA-DLC", "cccc-ws1", "ffff-ws2b"])
        self.assertEqual(s.extra, {"group": [1, "기본"], "unlisted": ["eeee-new"]})
        make_civ_db(self.root / "b" / "Mods.sqlite", selected=2)
        other = civ6.Civ6Adapter(catalog.Game(appid="1", slug="test-civ", config_files=[self.root / "b" / "Mods.sqlite"]))
        self.assertEqual(other.read_state().active, ["AAAA-DLC", "dddd-ws2", "ffff-ws2b"])

    def test_list_mods_names_sources_and_states(self):
        ms = {m.id: m for m in self.ad.list_mods()}
        self.assertEqual(len(ms), len(MODS))
        self.assertEqual(ms["cccc-ws1"].title, "하나")            # ko_KR 먼저
        self.assertEqual(ms["dddd-ws2"].title, "Two")             # 없으면 en_US
        self.assertEqual(ms["AAAA-DLC"].title, "Expansion1")      # 번역이 없으면 태그를 다듬는다
        self.assertEqual(ms["bbbb-tut"].title, "Tutorial")
        self.assertEqual([ms[i].source for i in ("AAAA-DLC", "cccc-ws1")], ["official", "workshop"])
        self.assertEqual(ms["dddd-ws2"].workshop_id, "222")
        self.assertIsNone(ms["AAAA-DLC"].workshop_id)
        self.assertEqual([ms[i].extra["enabled"] for i in ("AAAA-DLC", "bbbb-tut", "eeee-new")], [True, False, None])

    def test_pretty_tag(self):
        self.assertEqual(civ6.pretty_tag("LOC_JULIUS_CAESAR_MOD_TITLE"), "Julius Caesar")
        self.assertEqual(civ6.pretty_tag("LOC_RE0_PLEIADES_WATCHTOWER_NAME"), "Re0 Pleiades Watchtower")
        self.assertEqual(civ6.pretty_tag("그냥 이름"), "그냥 이름")

    def test_source_kinds(self):
        self.assertEqual(civ6._source(None), ("local", None))
        self.assertEqual(civ6._source("C:\\Users\\x\\Mods\\M\\M.modinfo"), ("local", None))
        self.assertEqual(civ6._source(WS.replace("/", "\\") + "\\9\\a.modinfo"), ("workshop", "9"))

    def test_no_or_two_selected_groups_fail(self):
        for sel in ("update ModGroups set Selected=0", "update ModGroups set Selected=1"):
            c = sqlite3.connect(self.db)
            c.execute(sel)
            c.commit()
            c.close()
            with self.assertRaises(civ6.Civ6Error):
                self.ad.read_state()

    def test_duplicate_mod_id_fails(self):
        c = sqlite3.connect(self.db)
        c.execute("insert into Mods(ScannedFileRowId, ModId, Version) values (1, 'cccc-ws1', 2)")
        c.commit()
        c.close()
        with self.assertRaises(civ6.Civ6Error):
            self.ad.read_state()

    def test_find_by_id_or_workshop(self):
        self.assertEqual([m.id for m in self.ad.find("CCCC-WS1")], ["cccc-ws1"])
        self.assertEqual(sorted(m.id for m in self.ad.find("222")), ["dddd-ws2", "ffff-ws2b"])
        self.assertEqual(self.ad.find("없음"), [])


class WriteTest(Civ6Base):
    def change(self, enable=(), disable=()):
        cur = self.ad.read_state()
        new = self.ad.with_changes(cur, list(enable), list(disable))
        return self.ad.write_state(new, "t", expected=cur)

    def test_disable_and_enable_touch_only_selected_group(self):
        other_before = group_rows(self.db, 2)
        self.change(disable=["cccc-ws1"], enable=["dddd-ws2"])
        self.assertEqual(self.ad.read_state().active, ["AAAA-DLC", "dddd-ws2", "ffff-ws2b"])
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 1)
        self.assertEqual(group_rows(self.db, 2), other_before)

    def test_enable_unlisted_inserts_item_and_disable_unlisted_leaves_it(self):
        self.change(disable=["eeee-new"])
        self.assertNotIn("eeee-new", group_rows(self.db, 1))       # 게임이 정할 일을 대신 정하지 않는다
        self.change(enable=["eeee-new"])
        self.assertEqual(group_rows(self.db, 1)["eeee-new"], 0)
        self.assertEqual(self.ad.read_state().extra["unlisted"], [])

    def test_backup_contains_db_and_saves(self):
        b = self.change(disable=["AAAA-DLC"])
        items = backup.read_manifest(b)["items"]
        self.assertEqual([Path(i["src"]) for i in items], [self.db, self.saves])
        self.assertTrue(items[0]["files"][0]["sqlite"])

    def test_unknown_id_is_refused_and_nothing_changes(self):
        before = group_rows(self.db, 1)
        cur = self.ad.read_state()
        with self.assertRaises(civ6.Civ6Error):
            self.ad.write_state(adapter.State(cur.active + ["없는모드"], cur.extra), "t", expected=cur)
        self.assertEqual(group_rows(self.db, 1), before)

    def test_group_switched_in_game_is_stale(self):
        cur = self.ad.read_state()
        c = sqlite3.connect(self.db)
        c.execute("update ModGroups set Selected = (ModGroupRowId = 2)")
        c.commit()
        c.close()
        with self.assertRaises(adapter.StaleState):
            self.ad.write_state(self.ad.with_changes(cur, disable=["AAAA-DLC"]), "t", expected=cur)
        self.assertEqual(group_rows(self.db, 2)["AAAA-DLC"], 0)

    def test_refused_while_game_running(self):
        self.on = ["CivilizationVI.exe"]
        with self.assertRaises(running.GameRunning):
            self.change(disable=["AAAA-DLC"])
        self.assertEqual(group_rows(self.db, 1)["AAAA-DLC"], 0)

    def test_unsorted_input_is_normalized(self):
        cur = self.ad.read_state()
        new = adapter.State(["ffff-ws2b", "AAAA-DLC"], cur.extra)  # 순서가 뒤섞여도 정렬해서 비교한다
        self.ad.write_state(new, "t", expected=cur)
        self.assertEqual(self.ad.read_state().active, ["AAAA-DLC", "ffff-ws2b"])


class RegistryTest(Tmp):
    def test_known_and_unknown(self):
        g = catalog.Game(appid="289070", slug="civ6")
        self.assertIsInstance(adapters.get(g), civ6.Civ6Adapter)
        with self.assertRaises(adapters.NoAdapter):
            adapters.get(catalog.Game(appid="1", slug="모르는"))

    def test_real_catalog_points_at_localappdata(self):
        g = catalog.game("civ6")
        self.assertEqual(g.config_files[0].parts[-4:], ("Local", "Firaxis Games", "Sid Meier's Civilization VI", "Mods.sqlite"))


class GmCiv6Test(Civ6Base):
    def setUp(self):
        super().setUp()
        import gm
        self.gm = gm
        self._c = Patch(catalog, "game", lambda key, cat=None, ph=None: self.game)
        self._c.__enter__()

    def tearDown(self):
        self._c.__exit__()
        super().tearDown()

    def run_gm(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                rc = self.gm.main(list(argv))
            except SystemExit as e:
                rc, _ = 1, buf.write(str(e.code))
        return rc, buf.getvalue()

    def test_mods_lists_with_counts(self):
        rc, out = self.run_gm("mods", "test-civ")
        self.assertEqual(rc, 0)
        self.assertIn("6개 · 켜짐 3 · 꺼짐 2 · 기록 없음(꺼짐*) 1", out)
        rc, out = self.run_gm("mods", "test-civ", "--source", "official")
        self.assertIn("2개", out.splitlines()[-1])

    def test_disable_previews_then_writes(self):
        rc, out = self.run_gm("disable", "test-civ", "cccc-ws1")
        self.assertIn("미리 보기", out)
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 0)
        rc, out = self.run_gm("disable", "test-civ", "cccc-ws1", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertEqual(group_rows(self.db, 1)["cccc-ws1"], 1)
        self.assertIn("끄기: 하나", journal.recent("test-civ", 1)[0]["reason"])

    def test_enable_by_workshop_id_covers_all_its_mods(self):
        rc, out = self.run_gm("enable", "test-civ", "222", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("dddd-ws2", self.ad.read_state().active)

    def test_already_and_unknown_and_running(self):
        rc, out = self.run_gm("enable", "test-civ", "AAAA-DLC", "--yes")
        self.assertIn("이미 그 상태", out)
        self.assertEqual(backup.list_backups("test-civ"), [])
        rc, out = self.run_gm("enable", "test-civ", "없는것")
        self.assertEqual(rc, 1)
        self.assertIn("그런 모드가 없다", out)
        self.on = ["CivilizationVI.exe"]
        rc, out = self.run_gm("disable", "test-civ", "AAAA-DLC", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("실행 중", out)

    def test_locked_db_gives_human_message(self):
        other = sqlite3.connect(self.db, isolation_level=None)
        other.execute("BEGIN EXCLUSIVE")
        try:
            from core import settings
            with Patch(settings, "SQLITE_TIMEOUT_S", 0.2):
                rc, out = self.run_gm("disable", "test-civ", "AAAA-DLC", "--yes")
        finally:
            other.execute("ROLLBACK")
            other.close()
        self.assertEqual(rc, 1)
        self.assertIn("다른 프로그램", out)


if __name__ == "__main__":
    unittest.main()
