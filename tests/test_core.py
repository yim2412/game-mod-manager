"""공통 틀(백업·실행 확인·어댑터·수정본)을 임시 폴더로 잰다. 실제 게임·%APPDATA% 를 건드리지 않는다."""

import _winapi
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from core import adapter, backup, catalog, fork, running, settings  # noqa: E402
import scan_games  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._env = os.environ.get(settings.HOME_ENV)
        os.environ[settings.HOME_ENV] = str(self.root / "home")
        # 변이가 경로 분기를 뒤집으면 테스트가 진짜 %APPDATA% 에 백업·기록을 쓴다(2026-11-29 실제로 76줄·107개가 샜다).
        # 아무것도 쓰기 전에 멈춘다
        from core import journal, lock, paths
        for p in (paths.app_home(), paths.backups_root(), journal.journal_path(), lock.lock_path("x"), paths.dev_root()):
            if not p.is_relative_to(self.root):
                self.tearDown()
                raise RuntimeError(f"테스트 경로가 임시 폴더 밖이다: {p}")

    def tearDown(self):
        if self._env is None:
            os.environ.pop(settings.HOME_ENV, None)
        else:
            os.environ[settings.HOME_ENV] = self._env
        self.tmp.cleanup()

    def write(self, p: Path, text: str) -> Path:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def tree(self, d: Path) -> dict:
        return {f.relative_to(d).as_posix(): f.read_text(encoding="utf-8")
                for f in d.rglob("*") if f.is_file() and not backup.is_link(f)}


class BackupTest(Tmp):
    def make_sources(self):
        save = self.root / "Saves"
        self.write(save / "a.rws", "세이브A")
        self.write(save / "sub" / "b.rws", "세이브B")
        cfg = self.write(self.root / "Config" / "ModsConfig.xml", "<원본/>")
        return save, cfg, self.root / "없는곳"

    def test_roundtrip_restores_and_removes_extra(self):
        save, cfg, missing = self.make_sources()
        before = self.tree(save)
        d = backup.create("g", [save, cfg, missing], "테스트")
        self.assertEqual(backup.verify(d), [])
        kinds = [i["kind"] for i in backup.read_manifest(d)["items"]]
        self.assertEqual(kinds, ["dir", "file", "missing"])
        # 망가뜨린다
        self.write(save / "a.rws", "망가짐")
        self.write(save / "새파일.rws", "추가")
        cfg.write_text("<바뀜/>", encoding="utf-8")
        self.assertNotEqual(self.tree(save), before)  # 막지 않았다면 이 상태로 남는다
        r = backup.restore(d, yes=True, exe=[])
        self.assertEqual(self.tree(save), before)
        self.assertEqual(cfg.read_text(encoding="utf-8"), "<원본/>")
        self.assertFalse(missing.exists())
        # 복원 전 상태가 따로 남는다
        pre = Path(r["pre_backup"])
        self.assertEqual((pre / "00_Saves" / "a.rws").read_text(encoding="utf-8"), "망가짐")

    def test_preview_changes_nothing(self):
        save, cfg, _ = self.make_sources()
        d = backup.create("g", [cfg], "t")
        cfg.write_text("<바뀜/>", encoding="utf-8")
        r = backup.restore(d)
        self.assertEqual(len(r["plan"]), 1)
        self.assertIsNone(r["pre_backup"])
        self.assertEqual(cfg.read_text(encoding="utf-8"), "<바뀜/>")
        self.assertEqual(len(backup.list_backups("g")), 1)

    def test_tampered_backup_is_refused(self):
        save, cfg, _ = self.make_sources()
        d = backup.create("g", [save], "t")
        (d / "00_Saves" / "a.rws").write_text("변조", encoding="utf-8")
        self.assertEqual(len(backup.verify(d)), 1)
        self.write(save / "a.rws", "지금 상태")
        with self.assertRaises(backup.BackupError):
            backup.restore(d, yes=True, exe=[])
        self.assertEqual((save / "a.rws").read_text(encoding="utf-8"), "지금 상태")

    def test_missing_stored_file_is_reported(self):
        save, cfg, _ = self.make_sources()
        d = backup.create("g", [cfg], "t")
        (d / "00_ModsConfig.xml").unlink()
        self.assertEqual(len(backup.verify(d)), 1)

    def test_junction_is_not_followed_and_survives_restore(self):
        save, _, _ = self.make_sources()
        outside = self.root / "dev" / "fork"
        self.write(outside / "x.txt", "사본")
        _winapi.CreateJunction(str(outside), str(save / "link"))
        d = backup.create("g", [save], "t")
        item = backup.read_manifest(d)["items"][0]
        self.assertEqual(item["skipped_links"], ["link"])
        self.assertNotIn("link/x.txt", [f["path"] for f in item["files"]])
        backup.restore(d, yes=True, exe=[])
        self.assertTrue(os.path.isjunction(save / "link"))
        self.assertEqual((outside / "x.txt").read_text(encoding="utf-8"), "사본")

    def test_prune_keeps_newest_and_marked(self):
        cfg = self.write(self.root / "c.txt", "c")
        marked = backup.create("g", [cfg], "보존", keep=True)
        made = [backup.create("g", [cfg], f"{i}") for i in range(4)]
        stray = self.root / "home" / "backups" / "g" / "manifest없음"
        stray.mkdir()
        removed = backup.prune("g", keep_n=2)
        self.assertEqual(sorted(removed), sorted(made[:2]))
        left = backup.list_backups("g")
        self.assertEqual(left[:2], [made[3], made[2]])
        self.assertIn(marked, left)
        self.assertTrue(stray.exists())

    def test_failed_create_leaves_nothing(self):
        save, cfg, _ = self.make_sources()
        orig = backup._copy_file
        calls = []

        def boom(src, dst):
            calls.append(src)
            if len(calls) == 2:
                raise OSError("디스크 가득")
            return orig(src, dst)

        backup._copy_file = boom
        try:
            with self.assertRaises(OSError):
                backup.create("g", [save], "t")
        finally:
            backup._copy_file = orig
        self.assertEqual(list((self.root / "home" / "backups" / "g").iterdir()), [])


class RunningTest(unittest.TestCase):
    def test_match_is_case_insensitive(self):
        self.assertEqual(running.is_running(["RimWorldWin64.exe", "x.exe"], {"rimworldwin64.exe"}), ["RimWorldWin64.exe"])
        self.assertEqual(running.is_running(["x.exe"], {"rimworldwin64.exe"}), [])

    def test_empty_list_does_not_call_tasklist(self):
        orig = running.running_exes
        running.running_exes = lambda: (_ for _ in ()).throw(AssertionError("불렀다"))
        try:
            self.assertEqual(running.is_running([]), [])
        finally:
            running.running_exes = orig

    def test_tasklist_opens_no_console_window(self):
        import subprocess
        seen = {}
        real = subprocess.run

        def spy(*a, **k):
            seen.update(k)
            return real(*a, **k)

        subprocess.run = spy
        try:
            running.running_exes()
        finally:
            subprocess.run = real
        # 이 플래그가 없으면 창 없는 exe 에서 클릭할 때마다 콘솔 창이 깜빡인다
        self.assertTrue(seen.get("creationflags", 0) & subprocess.CREATE_NO_WINDOW)

    def test_real_tasklist_sees_python(self):
        self.assertIn(Path(sys.executable).name.lower(), running.running_exes())


class FakeAdapter(adapter.GameAdapter):
    """상태를 JSON 파일 하나에 두는 가짜 게임."""

    def __init__(self, game, on=(), corrupt=False):
        super().__init__(game)
        self.on, self.corrupt = list(on), corrupt

    def running(self):
        return self.on

    def read_state(self):
        return adapter.State(json.loads(self.game.config_files[0].read_text(encoding="utf-8")))

    def state_files(self):
        return [self.game.config_files[0]]

    def _write_state(self, new):
        active = new.active[:-1] if self.corrupt else new.active
        self.game.config_files[0].write_text(json.dumps(active), encoding="utf-8")


START = adapter.State(["core"])


class AdapterTest(Tmp):
    def make(self, **kw):
        cfg = self.write(self.root / "cfg.json", '["core"]')
        save = self.root / "Saves"
        self.write(save / "s1", "세이브")
        g = catalog.Game(appid="1", slug="fake", config_files=[cfg], save_dirs=[save])
        return FakeAdapter(g, **kw), cfg

    def test_write_backs_up_then_writes(self):
        a, cfg = self.make()
        b = a.write_state(adapter.State(["core", "harmony"]), "테스트", expected=START)
        self.assertEqual(a.read_state().active, ["core", "harmony"])
        self.assertEqual((b / "00_cfg.json").read_text(encoding="utf-8"), '["core"]')
        self.assertEqual((b / "01_Saves" / "s1").read_text(encoding="utf-8"), "세이브")

    def test_refuses_while_running(self):
        a, cfg = self.make(on=["Game.exe"])
        with self.assertRaises(adapter.GameRunning):
            a.write_state(adapter.State(["core", "x"]), "t", expected=START)
        self.assertEqual(cfg.read_text(encoding="utf-8"), '["core"]')
        self.assertEqual(backup.list_backups("fake"), [])

    def test_mismatch_is_rolled_back(self):
        a, cfg = self.make(corrupt=True)
        with self.assertRaises(adapter.WriteMismatch) as cm:
            a.write_state(adapter.State(["core", "x", "y"]), "t", expected=START)
        self.assertTrue((cm.exception.backup_dir / settings.MANIFEST).exists())
        self.assertTrue(cm.exception.restored)
        # 되돌리지 않았다면 ["core", "x"] 로 남았을 것이다
        self.assertEqual(json.loads(cfg.read_text(encoding="utf-8")), ["core"])

    def test_defaults_come_from_catalog(self):
        a, cfg = self.make()
        self.assertEqual(a.config_files(), [cfg])
        self.assertEqual(a.save_dirs(), [self.root / "Saves"])


class CatalogTest(Tmp):
    def test_lookup_by_slug_and_appid(self):
        p = self.write(self.root / "c.json", json.dumps({"anticheat_no_mods": {"_설명": "x", "9": "y"}, "games": {
            "294100": {"slug": "rimworld", "exe": ["R.exe"], "save_dirs": ["{userprofile}/S"]}}}))
        cat = catalog.load(p)
        ph = {"userprofile": "C:/U"}
        self.assertEqual(catalog.game("rimworld", cat, ph).appid, "294100")
        self.assertEqual(catalog.game("294100", cat, ph).save_dirs, [Path("C:/U/S")])
        self.assertEqual(catalog.no_mods(cat), {"9"})
        with self.assertRaises(catalog.UnknownGame):
            catalog.game("없음", cat, ph)

    def make_steam(self, vdf_text):
        steam = self.root / "Steam"
        other = self.root / "D_SteamLibrary"
        self.write(steam / "steamapps" / "libraryfolders.vdf", vdf_text.replace("OTHER", str(other).replace("\\", "\\\\")))
        self.write(steam / "steamapps" / "appmanifest_1.acf", "x")
        self.write(other / "steamapps" / "appmanifest_2.acf", "x")
        return steam, other

    def test_steam_library_per_game(self):
        from core import paths
        steam, other = self.make_steam('"libraryfolders" { "0" { "path" "OTHER" } }')
        self.assertEqual(paths.steam_library_of("1", steam), steam)
        self.assertEqual(paths.steam_library_of("2", steam), other)   # 둘째 드라이브에 깐 게임
        self.assertIsNone(paths.steam_library_of("3", steam))
        cat = {"games": {"2": {"slug": "g2", "exe": ["g.exe"], "local_mod_dirs": ["{steam_common}/G2/Mods"]}}}
        orig = paths.steam_path
        paths.steam_path = lambda: steam
        try:
            g = catalog.game("2", cat)
        finally:
            paths.steam_path = orig
        self.assertEqual(g.local_mod_dirs, [other / "steamapps" / "common" / "G2" / "Mods"])

    def test_frozen_exe_reads_own_catalog_unless_repo_given(self):
        from core import paths, settings as st
        meipass = self.root / "_internal"
        self.write(meipass / "catalog.json", "{}")
        repo = self.root / "repo"
        self.write(repo / "catalog.json", "{}")
        saved = (getattr(sys, "frozen", None), getattr(sys, "_MEIPASS", None), os.environ.get(st.REPO_ENV))
        sys.frozen, sys._MEIPASS = True, str(meipass)
        try:
            os.environ.pop(st.REPO_ENV, None)
            self.assertEqual(paths._repo_root(), meipass)              # 받은 사람: exe 안의 사본
            os.environ[st.REPO_ENV] = str(repo)
            self.assertEqual(paths._repo_root(), repo)                 # 개발: 저장소 것
            os.environ[st.REPO_ENV] = str(self.root / "없는곳")
            self.assertEqual(paths._repo_root(), meipass)              # 잘못 가리키면 사본으로
        finally:
            for name, v in (("frozen", saved[0]), ("_MEIPASS", saved[1])):
                if v is None:
                    delattr(sys, name)
                else:
                    setattr(sys, name, v)
            if saved[2] is None:
                os.environ.pop(st.REPO_ENV, None)
            else:
                os.environ[st.REPO_ENV] = saved[2]
        self.assertEqual(paths._repo_root(), Path(paths.__file__).resolve().parents[2])

    def test_broken_library_file_is_not_fatal(self):
        from core import paths
        steam, _ = self.make_steam('"libraryfolders" { "0" { "path" ')
        self.assertIsNone(paths.steam_library_of("2", steam))  # 깨진 파일 때문에 예외로 죽지 않고 "모름"

    def test_real_catalog_expands(self):
        # 실제 catalog.json 의 모든 자리표시자가 풀리는지(오타 방지)
        cat = catalog.load()
        for appid in cat["games"]:
            g = catalog.game(appid, cat)
            self.assertTrue(g.exe, f"{g.slug} exe 비어 있음")


class ForkTest(Tmp):
    def make_origin(self):
        src = self.root / "workshop" / "123"
        self.write(src / "About" / "About.xml", "<name>원본</name>")
        return src

    def test_fork_copies_and_records(self):
        d = fork.fork("rim", self.make_origin(), "123", "Allow: Tool?", 100, dev_root=self.root / "dev")
        self.assertEqual(d.name, "Allow_ Tool_")
        self.assertEqual((d / "About" / "About.xml").read_text(encoding="utf-8"), "<name>원본</name>")
        m = fork.read_meta(d)
        self.assertEqual((m["origin_workshop_id"], m["origin_updated"]), ("123", 100))
        self.assertEqual(fork.list_forks("rim", self.root / "dev"), [d])
        with self.assertRaises(fork.ForkError):
            fork.fork("rim", self.make_origin(), "123", "Allow: Tool?", 100, dev_root=self.root / "dev")

    def test_fork_missing_origin(self):
        with self.assertRaises(fork.ForkError):
            fork.fork("rim", self.root / "없음", "1", "t", 1, dev_root=self.root / "dev")

    def test_stale(self):
        d = fork.fork("rim", self.make_origin(), "123", "t", 100, dev_root=self.root / "dev")
        self.assertTrue(fork.is_stale(d, 101))
        self.assertFalse(fork.is_stale(d, 100))
        self.assertFalse(fork.is_stale(d, None))
        d2 = fork.fork("rim", self.make_origin(), "124", "t2", None, dev_root=self.root / "dev")
        self.assertFalse(fork.is_stale(d2, 999))

    def test_link_and_unlink(self):
        d = fork.fork("rim", self.make_origin(), "123", "t", 1, dev_root=self.root / "dev")
        mods = self.root / "Mods"
        lnk = fork.link(d, mods)
        self.assertTrue(os.path.isjunction(lnk))
        self.assertFalse(str(fork.link_target(lnk)).startswith("\\\\?\\"))
        self.assertEqual(fork.link(d, mods), lnk)  # 같은 대상이면 그대로
        fork.unlink(lnk)
        self.assertFalse(lnk.exists())
        self.assertTrue((d / "About" / "About.xml").exists())

    def test_link_refuses_real_folder_and_other_target(self):
        d = fork.fork("rim", self.make_origin(), "123", "t", 1, dev_root=self.root / "dev")
        mods = self.root / "Mods"
        self.write(mods / "t" / "진짜.txt", "x")
        with self.assertRaises(fork.ForkError):
            fork.link(d, mods)
        other = self.root / "other" / "t"
        other.mkdir(parents=True)
        mods2 = self.root / "Mods2"
        mods2.mkdir()
        _winapi.CreateJunction(str(other), str(mods2 / "t"))
        with self.assertRaises(fork.ForkError):
            fork.link(d, mods2)

    def test_unlink_refuses_real_folder(self):
        real = self.write(self.root / "Mods" / "t" / "내용.txt", "지우면 안 됨").parent
        with self.assertRaises(fork.ForkError):
            fork.unlink(real)
        self.assertTrue((real / "내용.txt").exists())

    def test_scan_reports_stale_fork(self):
        dev = self.root / "dev"
        fork.fork("rim", self.make_origin(), "123", "t", 100, dev_root=dev)
        fork.fork("rim", self.make_origin(), "777", "구독없음", 100, dev_root=dev)
        saved = scan_games.DEV_ROOT
        scan_games.DEV_ROOT = dev
        try:
            out = {f["origin_workshop_id"]: f for f in scan_games.forks_of("rim", [{"id": "123", "timeupdated": 200}])}
        finally:
            scan_games.DEV_ROOT = saved
        self.assertTrue(out["123"]["stale"])
        self.assertTrue(out["123"]["origin_subscribed"])
        self.assertFalse(out["777"]["stale"])
        self.assertFalse(out["777"]["origin_subscribed"])


class MoreBackupTest(Tmp):
    def test_nested_junction_survives_restore(self):
        save = self.root / "Saves"
        self.write(save / "sub" / "a.txt", "a")
        outside = self.write(self.root / "dev" / "x.txt", "사본").parent
        _winapi.CreateJunction(str(outside), str(save / "sub" / "link"))
        d = backup.create("g", [save], "t")
        self.write(save / "sub" / "a.txt", "바뀜")
        backup.restore(d, yes=True, exe=[])
        self.assertEqual((save / "sub" / "a.txt").read_text(encoding="utf-8"), "a")
        self.assertTrue(os.path.isjunction(save / "sub" / "link"))
        self.assertTrue((outside / "x.txt").exists())

    def test_plan_says_missing_is_left_alone(self):
        d = backup.create("g", [self.root / "없음", self.write(self.root / "c.txt", "c")], "t")
        plan = dict(backup.restore(d)["plan"])
        self.assertIn("없었음", plan[str(self.root / "없음")])
        self.assertIn("되돌림", plan[str(self.root / "c.txt")])

    def test_placeholders_use_given_steam(self):
        from core import paths
        ph = paths.placeholders(Path("X:/S"))
        self.assertEqual(Path(ph["steam_common"]), Path("X:/S/steamapps/common"))


class GmTest(Tmp):
    """gm.py 를 가짜 catalog 로 돌린다."""

    def setUp(self):
        super().setUp()
        import gm
        self.gm = gm
        self.cfg = self.write(self.root / "Config" / "c.xml", "<원본/>")
        self.cat = {"anticheat_no_mods": {"578080": "PUBG"}, "games": {
            "1": {"slug": "fake", "exe": ["Game.exe"], "config_files": [str(self.cfg)], "save_dirs": []},
            "2": {"slug": "empty", "exe": ["E.exe"]}}}
        self._saved = (catalog.load, gm.running.is_running, gm.paths.steam_path, gm.paths.DEV_ROOT)
        catalog.load = lambda path=None: self.cat
        self.on = []
        gm.running.is_running = lambda exes, current=None: list(self.on)

    def tearDown(self):
        catalog.load, self.gm.running.is_running, self.gm.paths.steam_path, self.gm.paths.DEV_ROOT = self._saved
        super().tearDown()

    def run_gm(self, *argv):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                rc = self.gm.main(list(argv))
            except SystemExit as e:
                rc, _ = 1, buf.write(str(e.code))
        return rc, buf.getvalue()

    def test_anticheat_refused_with_reason(self):
        rc, out = self.run_gm("status", "578080")
        self.assertEqual(rc, 1)
        self.assertIn("안티치트", out)

    def test_unknown_game_fails(self):
        self.assertEqual(self.run_gm("status", "없는게임")[0], 1)

    def test_backup_without_paths_fails(self):
        rc, out = self.run_gm("backup", "empty")
        self.assertEqual(rc, 1)
        self.assertIn("백업할 경로", out)

    def test_restore_yes_refused_while_running(self):
        self.assertEqual(self.run_gm("backup", "fake")[0], 0)
        d = backup.list_backups("fake")[0]
        self.cfg.write_text("<바뀜/>", encoding="utf-8")
        self.on = ["Game.exe"]
        rc, out = self.run_gm("restore", str(d), "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("실행 중", out)
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), "<바뀜/>")
        # 게임을 끄면 된다 — 막지 않았다면 위에서 이미 이렇게 됐을 것이다
        self.on = []
        rc, out = self.run_gm("restore", str(d), "--yes")
        self.assertEqual(rc, 0)
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), "<원본/>")
        self.assertIn("복원 전 상태 백업", out)

    def test_restore_preview_does_not_write(self):
        self.run_gm("backup", "fake")
        d = backup.list_backups("fake")[0]
        self.cfg.write_text("<바뀜/>", encoding="utf-8")
        self.on = ["Game.exe"]  # 미리 보기는 실행 중이어도 된다
        rc, out = self.run_gm("restore", str(d))
        self.assertEqual(rc, 0)
        self.assertIn("미리 보기", out)
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), "<바뀜/>")

    def test_link_errors(self):
        rc, out = self.run_gm("link", "empty", "x")
        self.assertIn("dev 폴더가 없다", out)
        self.gm.paths.DEV_ROOT = self.root / "dev"
        (self.root / "dev" / "empty" / "x").mkdir(parents=True)
        rc, out = self.run_gm("link", "empty", "x")
        self.assertEqual(rc, 1)
        self.assertIn("local_mod_dirs", out)

    def test_fork_needs_steam_and_item(self):
        self.gm.paths.steam_path = lambda: None
        rc, out = self.run_gm("fork", "fake", "123")
        self.assertIn("Steam 경로", out)
        steam = self.root / "Steam"
        (steam / "steamapps").mkdir(parents=True)
        self.gm.paths.steam_path = lambda: steam
        rc, out = self.run_gm("fork", "fake", "123")
        self.assertIn("창작마당 항목이 없다", out)
        self.write(steam / "steamapps" / "workshop" / "content" / "1" / "123" / "a.txt", "x")
        self.gm.paths.DEV_ROOT = self.root / "dev"
        rc, out = self.run_gm("fork", "fake", "123")
        self.assertEqual(rc, 0, out)
        self.assertTrue((self.root / "dev" / "fake" / "123" / "a.txt").exists())


class ScanReportTest(Tmp):
    def test_fork_lines_and_failure(self):
        import contextlib
        import io
        fake = {"steam_path": "S", "games": [{"platform": "steam", "slug": "rim", "name": "R", "workshop": [], "local_mods": [],
                                             "forks": [{"dir": "d1", "error": "망가짐"},
                                                       {"dir": "d2", "stale": True, "origin_subscribed": True, "origin_title": "새것", "origin_workshop_id": "1"},
                                                       {"dir": "d3", "stale": False, "origin_subscribed": False, "origin_title": "끊김", "origin_workshop_id": "2"},
                                                       {"dir": "d4", "stale": False, "origin_subscribed": True, "origin_title": "멀쩡", "origin_workshop_id": "3"}]}]}
        saved = (scan_games.scan, scan_games.OUT, sys.argv)
        scan_games.scan, scan_games.OUT, sys.argv = (lambda: fake), self.root / "g.json", ["x", "--quiet"]
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = scan_games.main()
        finally:
            scan_games.scan, scan_games.OUT, sys.argv = saved
        out = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("[FAIL] 수정본 읽기 실패", out)
        self.assertIn("[주의] 원본이 수정본보다 새로움: rim 새것", out)
        self.assertIn("[주의] 원본 구독 없음 → 원본 업데이트를 알 수 없음: rim 끊김", out)
        self.assertNotIn("멀쩡", out)


if __name__ == "__main__":
    unittest.main()
