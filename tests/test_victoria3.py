"""빅토리아 3 어댑터를 가짜 런처 DB·content_load.json 으로 잰다. 표 구조는 진짜(2026-11-29 실측)의 필요한 열만, ID·이름은 지어낸 것."""

import json
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import adapters  # noqa: E402
from adapters import victoria3 as v3  # noqa: E402
from core import adapter, catalog, running, safeio  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

SCHEMA = """
CREATE TABLE `mods` (`id` char(36) primary key, `steamId` varchar(255), `displayName` varchar(255), `dirPath` varchar(255),
  `status` varchar(255), `source` varchar(255));
CREATE TABLE `playsets` (`id` char(36) primary key, `name` varchar(255), `isActive` boolean, `isRemoved` boolean default '0',
  `updatedOn` bigint);
CREATE TABLE `playsets_mods` (`playsetId` char(36) not null, `modId` char(36) not null, `enabled` boolean default '1', `position` integer,
  foreign key(`playsetId`) references `playsets`(`id`) on delete CASCADE, foreign key(`modId`) references `mods`(`id`) on delete CASCADE);
"""
WS = "C:\\Program Files (x86)\\Steam\\steamapps\\workshop\\content\\529340"
# id, 창작마당 번호, 이름, 플레이셋 (위치, 켜짐) — None 이면 플레이셋에 없음
MODS = [
    ("m-a", "100", "프레임워크", (0, 1)),
    ("m-b", "200", "B 모드", (1, 0)),
    ("m-c", "300", "C 모드", (2, 1)),
    ("m-d", "400", "D 모드", (3, 1)),
    ("m-e", "500", "구독만 함", None),
]
EXTRA = {"disabledDLC": [], "enabledUGC": []}


def path_of(wid):
    return f"{WS}\\{wid}"


def make_vic(root: Path, loaded=None, active=1) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    db = root / "launcher-v2.sqlite"
    c = sqlite3.connect(db)
    c.executescript(SCHEMA)
    c.execute("insert into playsets values ('p1', '내 플레이셋', ?, 0, 1)", (active,))
    c.execute("insert into playsets values ('p2', '다른 것', 0, 0, 1)")
    for mid, wid, name, ps in MODS:
        c.execute("insert into mods values (?, ?, ?, ?, 'ready_to_play', 'steam')", (mid, wid, name, path_of(wid)))
        if ps:
            c.execute("insert into playsets_mods values ('p1', ?, ?, ?)", (mid, ps[1], ps[0]))
    c.execute("insert into playsets_mods values ('p2', 'm-b', 1, 0)")
    c.commit()
    c.close()
    if loaded is None:
        loaded = [w for _, w, _, ps in MODS if ps and ps[1]]
    cl = root / "content_load.json"
    cl.write_text(json.dumps({"enabledMods": [{"path": path_of(w)} for w in loaded], **EXTRA}, separators=(",", ":")),
                  encoding="utf-8")
    return db, cl


def playset(db, pid="p1"):
    c = sqlite3.connect(db)
    try:
        return [(m, e) for m, e in c.execute("select modId, enabled from playsets_mods where playsetId=? order by position", (pid,))]
    finally:
        c.close()


def loaded_ids(cl):
    by_path = {path_of(w): m for m, w, _, _ in MODS}
    return [by_path[x["path"]] for x in json.loads(cl.read_text(encoding="utf-8"))["enabledMods"]]


class Vic3Base(Tmp):
    def setUp(self):
        super().setUp()
        self.db, self.cl = make_vic(self.root / "Victoria 3")
        self.game = catalog.Game(appid="529340", slug="test-vic", exe=["victoria3.exe", "Paradox Launcher.exe"],
                                 config_files=[self.db, self.cl], save_dirs=[])
        self.ad = v3.Victoria3Adapter(self.game)
        self.on = []
        self._p = Patch(running, "is_running", lambda exes, current=None: [e for e in exes if e in self.on])
        self._p.__enter__()

    def tearDown(self):
        self._p.__exit__()
        super().tearDown()

    def change(self, enable=(), disable=()):
        cur = self.ad.read_state()
        return self.ad.write_state(self.ad.with_changes(cur, list(enable), list(disable)), "t", expected=cur)


class ReadTest(Vic3Base):
    def test_state_in_load_order(self):
        s = self.ad.read_state()
        self.assertEqual(s.active, ["m-a", "m-c", "m-d"])
        self.assertEqual(s.extra["playset"], ["p1", "내 플레이셋"])
        self.assertEqual(s.extra["order"], [["m-a", True], ["m-b", False], ["m-c", True], ["m-d", True]])

    def test_list_mods_positions_and_drift_note(self):
        self.db, self.cl = make_vic(self.root / "drift", loaded=["100", "200", "300"])  # D 는 빠지고 꺼진 B 가 들어 있다
        ad = v3.Victoria3Adapter(catalog.Game(appid="1", slug="test-vic", config_files=[self.db]))
        ms = ad.list_mods()
        self.assertEqual([m.id for m in ms], ["m-a", "m-b", "m-c", "m-d", "m-e"])
        by = {m.id: m for m in ms}
        self.assertEqual([by[i].extra["enabled"] for i in ("m-a", "m-b", "m-e")], [True, False, None])
        self.assertEqual(by["m-d"].extra["position"], 3)
        self.assertIn("빠져", by["m-d"].extra["note"])
        self.assertIn("들어 있음", by["m-b"].extra["note"])
        self.assertIsNone(by["m-a"].extra["note"])
        self.assertEqual((by["m-a"].workshop_id, by["m-a"].source), ("100", "workshop"))

    def test_needs_exactly_one_active_playset(self):
        db, _ = make_vic(self.root / "none", active=0)
        with self.assertRaises(v3.Vic3Error):
            v3.Victoria3Adapter(catalog.Game(appid="1", slug="x", config_files=[db])).read_state()

    def test_state_files_are_both(self):
        self.assertEqual(self.ad.state_files(), [self.db, self.cl])


class WriteTest(Vic3Base):
    def test_disable_keeps_positions_and_rewrites_content_load(self):
        self.change(disable=["m-c"])
        self.assertEqual(playset(self.db), [("m-a", 1), ("m-b", 0), ("m-c", 0), ("m-d", 1)])
        self.assertEqual(loaded_ids(self.cl), ["m-a", "m-d"])
        self.assertEqual(playset(self.db, "p2"), [("m-b", 1)])  # 다른 플레이셋은 그대로

    def test_reenable_keeps_its_place_in_load_order(self):
        cur = self.ad.read_state()
        # 막지 않았다면: 공통 틀의 with_changes 는 새로 켠 것을 맨 뒤에 붙인다 → B 가 D 뒤로 가서 덮어쓰는 순서가 바뀐다
        naive = adapter.GameAdapter.with_changes(self.ad, cur, enable=["m-b"])
        self.assertEqual(naive.active, ["m-a", "m-c", "m-d", "m-b"])
        self.change(enable=["m-b"])
        self.assertEqual(playset(self.db), [("m-a", 1), ("m-b", 1), ("m-c", 1), ("m-d", 1)])
        self.assertEqual(loaded_ids(self.cl), ["m-a", "m-b", "m-c", "m-d"])

    def test_enable_mod_not_in_playset_goes_last(self):
        self.change(enable=["m-e"])
        self.assertEqual(playset(self.db)[-1], ("m-e", 1))
        self.assertEqual(loaded_ids(self.cl)[-1], "m-e")

    def test_explicit_reorder_fills_enabled_slots(self):
        cur = self.ad.read_state()
        new = adapter.State(["m-d", "m-a", "m-c"], cur.extra)
        self.ad.write_state(new, "순서", expected=cur)
        self.assertEqual(playset(self.db), [("m-d", 1), ("m-b", 0), ("m-a", 1), ("m-c", 1)])  # 꺼진 B 는 자리를 지킨다
        self.assertEqual(loaded_ids(self.cl), ["m-d", "m-a", "m-c"])

    def test_content_load_format_and_other_keys_kept(self):
        self.cl.write_text(json.dumps({"enabledMods": [{"path": path_of(w)} for w in ("100", "300", "400")],
                                       "disabledDLC": ["x"], "enabledUGC": []}, separators=(",", ":")), encoding="utf-8")
        self.change(disable=["m-d"])
        raw = self.cl.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\n", raw)
        self.assertNotIn(b": ", raw)
        self.assertEqual(json.loads(raw)["disabledDLC"], ["x"])
        self.assertEqual(list(json.loads(raw)), ["enabledMods", "disabledDLC", "enabledUGC"])

    def fail_json(self):
        real = safeio.write_text_atomic

        def f(p, text, encoding="utf-8"):
            if Path(p).name == v3.CONTENT_LOAD:
                raise OSError("디스크 가득")
            return real(p, text, encoding)

        return Patch(safeio, "write_text_atomic", f)

    def test_json_failure_without_rollback_leaves_files_disagreeing(self):
        # 되돌리기를 끄면 DB 만 바뀌고 게임 파일은 옛것으로 남는다 — 아래 테스트가 되돌리기를 재고 있다는 증거
        before_db, before_cl = playset(self.db), self.cl.read_bytes()
        with self.fail_json(), Patch(adapter.GameAdapter, "_rollback", lambda self, b, t: None):
            with self.assertRaises(OSError):
                self.change(disable=["m-a"])
        self.assertNotEqual(playset(self.db), before_db)
        self.assertEqual(self.cl.read_bytes(), before_cl)

    def test_json_failure_rolls_back_db_too(self):
        before_db, before_cl = playset(self.db), self.cl.read_bytes()
        with self.fail_json():
            with self.assertRaises(OSError):
                self.change(disable=["m-a"])
        self.assertEqual(playset(self.db), before_db)
        self.assertEqual(self.cl.read_bytes(), before_cl)

    def test_launcher_rewrote_content_load_is_stale(self):
        cur = self.ad.read_state()
        self.cl.write_text(json.dumps({"enabledMods": [{"path": path_of("100")}], **EXTRA}), encoding="utf-8")
        with self.assertRaises(adapter.StaleState):
            self.ad.write_state(self.ad.with_changes(cur, disable=["m-c"]), "t", expected=cur)

    def test_refused_while_launcher_running(self):
        self.on = ["Paradox Launcher.exe"]
        with self.assertRaises(running.GameRunning):
            self.change(disable=["m-a"])
        self.assertEqual(playset(self.db)[0], ("m-a", 1))

    def test_unknown_mod_refused(self):
        cur = self.ad.read_state()
        with self.assertRaises(v3.Vic3Error):
            self.ad.write_state(adapter.State(cur.active + ["없음"], cur.extra), "t", expected=cur)
        self.assertEqual(loaded_ids(self.cl), ["m-a", "m-c", "m-d"])


class RegistryTest(unittest.TestCase):
    def test_registered_and_catalog(self):
        self.assertIs(adapters.REGISTRY["victoria3"], v3.Victoria3Adapter)
        g = catalog.game("victoria3")
        self.assertEqual([p.name for p in g.config_files], ["launcher-v2.sqlite", "content_load.json"])
        self.assertIn("Paradox Launcher.exe", g.exe)


if __name__ == "__main__":
    unittest.main()
