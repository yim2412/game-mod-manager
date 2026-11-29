"""쓰기 안전장치(원자적 쓰기·SQLite·잠금·기록·낡은 상태 거부·기준 원본)를 임시 폴더로 잰다.

보호 장치마다 "막지 않았으면 무엇이 일어났을지"를 먼저 보여 준다. 그게 없으면 보호를 뜯어내도 통과한다.
"""

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from core import adapter, backup, catalog, fork, journal, lock, running, safeio, settings  # noqa: E402
from test_core import FakeAdapter, START, Tmp  # noqa: E402


def make_db(p: Path, rows=("a",)) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p)
    c.execute("create table mods(id text, enabled int)")
    c.executemany("insert into mods values(?, 1)", [(r,) for r in rows])
    c.commit()
    c.close()
    return p


def rows(p: Path) -> list:
    with safeio.sqlite_ro(p) as c:
        return [r[0] for r in c.execute("select id from mods order by rowid")]


class Patch:
    """모듈 속성을 잠깐 바꾼다."""

    def __init__(self, obj, name, value):
        self.obj, self.name, self.value = obj, name, value

    def __enter__(self):
        self.old = getattr(self.obj, self.name)
        setattr(self.obj, self.name, self.value)

    def __exit__(self, *a):
        setattr(self.obj, self.name, self.old)


class AtomicWriteTest(Tmp):
    def test_crash_mid_write_keeps_original(self):
        p = self.write(self.root / "cfg.xml", "<원본/>")
        # 막지 않았다면: 그냥 열어 쓰다 죽으면 파일이 비어 버린다
        naive = self.write(self.root / "naive.xml", "<원본/>")
        with self.assertRaises(RuntimeError):
            with open(naive, "w", encoding="utf-8") as f:
                f.write("<반")
                raise RuntimeError("전원")
        self.assertNotEqual(naive.read_text(encoding="utf-8"), "<원본/>")

        def boom(f):
            f.write(b"<half")
            raise RuntimeError("전원")

        with self.assertRaises(RuntimeError):
            safeio._atomic(p, boom)
        self.assertEqual(p.read_text(encoding="utf-8"), "<원본/>")
        self.assertEqual([x.name for x in self.root.iterdir() if x.suffix == ".tmp"], [])

    def test_write_text_keeps_newlines_and_encoding(self):
        p = self.root / "a.txt"
        safeio.write_text_atomic(p, "한글\r\n둘\n")
        self.assertEqual(p.read_bytes(), "한글\r\n둘\n".encode("utf-8"))

    def test_replace_retries_then_gives_up_cleanly(self):
        p = self.write(self.root / "c.txt", "원본")
        real = os.replace
        calls = []

        def flaky(a, b):
            calls.append(1)
            if len(calls) <= 2:
                raise PermissionError("백신이 잡고 있음")
            return real(a, b)

        with Patch(settings, "REPLACE_RETRY_WAIT_S", 0), Patch(os, "replace", flaky):
            safeio.write_text_atomic(p, "새것")
        self.assertEqual(p.read_text(encoding="utf-8"), "새것")
        self.assertEqual(len(calls), 3)

        def always(a, b):
            raise PermissionError("계속 잡고 있음")

        with Patch(settings, "REPLACE_RETRY_WAIT_S", 0), Patch(os, "replace", always):
            with self.assertRaises(safeio.SafeIOError):
                safeio.write_text_atomic(p, "또")
        self.assertEqual(p.read_text(encoding="utf-8"), "새것")
        self.assertEqual([x.name for x in self.root.iterdir() if x.suffix == ".tmp"], [])

    def test_copy_keeps_mtime(self):
        src = self.write(self.root / "s.sav", "세이브")
        os.utime(src, (1_000_000_000, 1_000_000_000))
        dst = self.root / "out" / "s.sav"
        safeio.copy_atomic(src, dst)
        self.assertEqual(dst.read_text(encoding="utf-8"), "세이브")
        self.assertEqual(int(dst.stat().st_mtime), 1_000_000_000)


class SqliteTest(Tmp):
    def setUp(self):
        super().setUp()
        # 한글·작은따옴표가 든 경로(사용자명 '준', 문명 6 폴더 "Sid Meier's")에서 URI 가 깨지지 않는지도 같이 본다
        self.db = make_db(self.root / "준's dir" / "Mods.sqlite", ["a", "b"])

    def test_is_sqlite(self):
        self.assertTrue(safeio.is_sqlite(self.db))
        self.assertFalse(safeio.is_sqlite(self.write(self.root / "x.sqlite", "아님")))
        self.assertFalse(safeio.is_sqlite(self.root / "없음"))

    def test_tx_rolls_back_on_error(self):
        # 막지 않았다면: 자동 커밋 연결은 예외가 나도 앞의 변경이 남는다
        naive = make_db(self.root / "n.sqlite", ["a"])
        c = sqlite3.connect(naive, isolation_level=None)
        try:
            c.execute("delete from mods")
            raise RuntimeError("중간에 죽음")
        except RuntimeError:
            pass
        finally:
            c.close()
        self.assertEqual(rows(naive), [])

        with self.assertRaises(RuntimeError):
            with safeio.sqlite_tx(self.db) as c:
                c.execute("delete from mods")
                raise RuntimeError("중간에 죽음")
        self.assertEqual(rows(self.db), ["a", "b"])
        with safeio.sqlite_tx(self.db) as c:
            c.execute("insert into mods values('c', 1)")
        self.assertEqual(rows(self.db), ["a", "b", "c"])

    def test_missing_db_is_not_created(self):
        gone = self.root / "오타" / "Mods.sqlite"
        gone.parent.mkdir()
        # 막지 않았다면: connect 가 빈 DB 를 새로 만든다 → "모드가 하나도 없다"로 보인다
        sqlite3.connect(self.root / "오타" / "naive.sqlite").close()
        self.assertTrue((self.root / "오타" / "naive.sqlite").exists())
        for cm in (safeio.sqlite_tx, safeio.sqlite_ro):
            with self.assertRaises(safeio.SafeIOError):
                with cm(gone):
                    pass
        self.assertFalse(gone.exists())

    def test_tx_times_out_when_launcher_holds_lock(self):
        other = sqlite3.connect(self.db, isolation_level=None)
        other.execute("BEGIN IMMEDIATE")
        try:
            with Patch(settings, "SQLITE_TIMEOUT_S", 0.2):
                t = time.monotonic()
                with self.assertRaises(sqlite3.OperationalError):
                    with safeio.sqlite_tx(self.db):
                        pass
                self.assertLess(time.monotonic() - t, 5)
        finally:
            other.execute("ROLLBACK")
            other.close()

    def test_snapshot_ignores_uncommitted_and_restore_puts_back(self):
        other = sqlite3.connect(self.db, isolation_level=None)
        other.execute("BEGIN IMMEDIATE")
        other.execute("insert into mods values('반쯤', 1)")
        snap = self.root / "snap.sqlite"
        try:
            safeio.sqlite_snapshot(self.db, snap)
        finally:
            other.execute("ROLLBACK")
            other.close()
        self.assertEqual(rows(snap), ["a", "b"])
        with safeio.sqlite_tx(self.db) as c:
            c.execute("delete from mods")
        safeio.sqlite_restore(snap, self.db)
        self.assertEqual(rows(self.db), ["a", "b"])

    def test_restore_does_not_hang_on_locked_target(self):
        snap = self.root / "snap.sqlite"
        safeio.sqlite_snapshot(self.db, snap)
        other = sqlite3.connect(self.db, isolation_level=None)
        other.execute("BEGIN IMMEDIATE")
        try:
            with Patch(settings, "SQLITE_TIMEOUT_S", 0.2):
                with self.assertRaises(sqlite3.OperationalError):
                    safeio.sqlite_restore(snap, self.db)
        finally:
            other.execute("ROLLBACK")
            other.close()


class BackupSafetyTest(Tmp):
    def test_sqlite_roundtrip_through_backup(self):
        db = make_db(self.root / "Mods.sqlite", ["a", "b"])
        d = backup.create("g", [db], "t")
        f = backup.read_manifest(d)["items"][0]["files"][0]
        self.assertTrue(f.get("sqlite"))
        with safeio.sqlite_tx(db) as c:
            c.execute("delete from mods where id='a'")
        backup.restore(d, yes=True, exe=[])
        self.assertEqual(rows(db), ["a", "b"])

    def test_restore_refused_while_running_in_core(self):
        cfg = self.write(self.root / "c.xml", "<원본/>")
        d = backup.create("g", [cfg], "t")
        cfg.write_text("<바뀜/>", encoding="utf-8")
        with Patch(running, "is_running", lambda exes, current=None: [e for e in exes if e == "G.exe"]):
            with self.assertRaises(running.GameRunning):
                backup.restore(d, yes=True, exe=["G.exe"])
            self.assertEqual(cfg.read_text(encoding="utf-8"), "<바뀜/>")
            backup.restore(d, yes=True, exe=["Other.exe"])  # 같은 호출이 실행 중이 아니면 된다
        self.assertEqual(cfg.read_text(encoding="utf-8"), "<원본/>")
        last = journal.recent("g", 1)[0]
        self.assertEqual((last["action"], last["ok"]), ("restore", True))
        failed = [e for e in journal.recent("g") if e["action"] == "restore" and not e["ok"]]
        self.assertEqual(len(failed), 1)

    def test_restore_unknown_game_without_exe_is_refused(self):
        cfg = self.write(self.root / "c.xml", "<원본/>")
        d = backup.create("모르는게임", [cfg], "t")
        cfg.write_text("<바뀜/>", encoding="utf-8")
        with self.assertRaises(catalog.UnknownGame):
            backup.restore(d, yes=True)
        self.assertEqual(cfg.read_text(encoding="utf-8"), "<바뀜/>")

    def test_restore_only_some_items(self):
        a = self.write(self.root / "a.txt", "a")
        b = self.write(self.root / "b.txt", "b")
        d = backup.create("g", [a, b], "t")
        a.write_text("a2", encoding="utf-8")
        b.write_text("b2", encoding="utf-8")
        r = backup.restore(d, yes=True, exe=[], only=[a])
        self.assertEqual((a.read_text(encoding="utf-8"), b.read_text(encoding="utf-8")), ("a", "b2"))
        self.assertEqual(len(r["plan"]), 1)

    def test_prune_journals_only_when_something_removed(self):
        cfg = self.write(self.root / "c.txt", "c")
        backup.create("g", [cfg], "1")
        backup.prune("g", keep_n=5)
        self.assertNotIn("prune", [e["action"] for e in journal.recent("g")])  # 매번 빈 기록이 쌓이면 화면이 가려진다
        backup.create("g", [cfg], "2")
        backup.prune("g", keep_n=1)
        self.assertEqual(journal.recent("g", 1)[0]["action"], "prune")

    def test_restore_refused_while_locked(self):
        cfg = self.write(self.root / "c.xml", "<원본/>")
        d = backup.create("g", [cfg], "t")
        cfg.write_text("<바뀜/>", encoding="utf-8")
        holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            p = lock.lock_path("g")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"pid": holder.pid, "at": "지금"}), encoding="utf-8")
            with self.assertRaises(lock.Locked):
                backup.restore(d, yes=True, exe=[])
            self.assertEqual(cfg.read_text(encoding="utf-8"), "<바뀜/>")
        finally:
            holder.kill()
            holder.wait()


class LockTest(Tmp):
    def plant(self, slug, content):
        p = lock.lock_path(slug)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def test_live_holder_blocks_dead_holder_is_taken_over(self):
        holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.plant("g", json.dumps({"pid": holder.pid}))
            with self.assertRaises(lock.Locked):
                with lock.game_lock("g"):
                    pass
        finally:
            holder.kill()
            holder.wait()
        self.assertFalse(lock.pid_alive(holder.pid))
        with lock.game_lock("g"):
            self.assertEqual(json.loads(lock.lock_path("g").read_text(encoding="utf-8"))["pid"], os.getpid())
        self.assertFalse(lock.lock_path("g").exists())

    def test_unreadable_lock_only_stale_when_old(self):
        p = self.plant("g", "")
        with self.assertRaises(lock.Locked):
            with lock.game_lock("g"):
                pass
        old = time.time() - settings.LOCK_UNREADABLE_STALE_S - 5
        os.utime(p, (old, old))
        with lock.game_lock("g"):
            pass

    def test_reentrant_same_thread_but_not_other_thread(self):
        errors = []
        with lock.game_lock("g"):
            with lock.game_lock("g"):
                pass
            self.assertTrue(lock.lock_path("g").exists())  # 안쪽이 끝나도 바깥이 쥐고 있다

            def other():
                try:
                    with lock.game_lock("g"):
                        pass
                except lock.Locked as e:
                    errors.append(e)

            t = threading.Thread(target=other)
            t.start()
            t.join()
        self.assertEqual(len(errors), 1)
        self.assertFalse(lock.lock_path("g").exists())

    def test_released_after_exception_and_slugs_independent(self):
        with self.assertRaises(ValueError):
            with lock.game_lock("g"):
                with lock.game_lock("h"):
                    raise ValueError("x")
        self.assertFalse(lock.lock_path("g").exists())
        self.assertFalse(lock.lock_path("h").exists())


class JournalTest(Tmp):
    def test_recent_newest_first_filtered_and_skips_broken(self):
        journal.record("a", "g", n=1)
        journal.record("b", "h")
        with open(journal.journal_path(), "a", encoding="utf-8") as f:
            f.write('{"쓰다 끊긴 줄\n')
        journal.record("c", "g", ok=False, error="x")
        self.assertEqual([e["action"] for e in journal.recent()], ["c", "b", "a"])
        self.assertEqual([e["action"] for e in journal.recent("g")], ["c", "a"])
        self.assertEqual(len(journal.recent(n=1)), 1)
        self.assertFalse(journal.recent("g")[0]["ok"])

    def test_record_failure_only_warns(self):
        home = Path(os.environ[settings.HOME_ENV])
        home.parent.mkdir(parents=True, exist_ok=True)
        home.write_text("폴더가 아니라 파일", encoding="utf-8")
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            journal.record("x", "g")
        self.assertEqual(len(w), 1)


class BrokenWriter(FakeAdapter):
    def _write_state(self, new):
        self.game.config_files[0].write_text('["co', encoding="utf-8")
        raise OSError("쓰다가 죽음")


class AdapterSafetyTest(Tmp):
    def make(self, cls=FakeAdapter, **kw):
        cfg = self.write(self.root / "cfg.json", '["core"]')
        g = catalog.Game(appid="1", slug="fake", config_files=[cfg], save_dirs=[])
        return cls(g, **kw), cfg

    def test_stale_state_is_refused(self):
        a, cfg = self.make()
        seen = a.read_state()
        cfg.write_text('["core", "게임안에서켬"]', encoding="utf-8")  # 사용자가 게임 안 모드 화면에서 바꿨다
        # 막지 않았다면: 화면에서 본 상태에 하나를 더해 쓰면 게임 안에서 켠 것이 사라진다
        self.assertNotIn("게임안에서켬", seen.active + ["harmony"])
        with self.assertRaises(adapter.StaleState):
            a.write_state(adapter.State(seen.active + ["harmony"]), "t", expected=seen)
        self.assertEqual(json.loads(cfg.read_text(encoding="utf-8")), ["core", "게임안에서켬"])
        self.assertEqual(backup.list_backups("fake"), [])
        self.assertEqual(journal.recent("fake", 1)[0]["error_type"], "StaleState")

    def test_missing_state_file_is_refused(self):
        a, cfg = self.make()

        class Typo(FakeAdapter):
            def state_files(self):
                return [cfg.parent / "오타.json"]

        t = Typo(a.game)
        with self.assertRaises(adapter.MissingStateFile):
            t.write_state(adapter.State(["core", "x"]), "t", expected=START)
        self.assertEqual(backup.list_backups("fake"), [])
        self.assertEqual(json.loads(cfg.read_text(encoding="utf-8")), ["core"])

    def test_crash_in_write_is_rolled_back(self):
        a, cfg = self.make(BrokenWriter)
        with self.assertRaises(OSError):
            a.write_state(adapter.State(["core", "x"]), "t", expected=START)
        self.assertEqual(json.loads(cfg.read_text(encoding="utf-8")), ["core"])
        self.assertFalse(journal.recent("fake", 1)[0]["ok"])

    def test_rollback_is_what_fixes_mismatch(self):
        # 되돌리기를 끄면 틀어진 값이 남는다 — 아래 assert 가 되돌리기를 재고 있다는 증거
        a, cfg = self.make(corrupt=True)
        with Patch(adapter.GameAdapter, "_rollback", lambda self, b, t: None):
            with self.assertRaises(adapter.WriteMismatch):
                a.write_state(adapter.State(["core", "x", "y"]), "t", expected=START)
        self.assertEqual(json.loads(cfg.read_text(encoding="utf-8")), ["core", "x"])

    def test_success_is_journaled_and_locked(self):
        a, cfg = self.make()
        seen_lock = []

        class Spy(FakeAdapter):
            def _write_state(self, new):
                seen_lock.append(lock.lock_path("fake").exists())
                super()._write_state(new)

        Spy(a.game).write_state(adapter.State(["core", "x"]), "켜기", expected=START)
        e = journal.recent("fake", 1)[0]
        self.assertEqual((e["action"], e["ok"], e["before"], e["after"], e["reason"]),
                         ("write_state", True, ["core"], ["core", "x"], "켜기"))
        self.assertEqual(seen_lock, [True])
        self.assertFalse(lock.lock_path("fake").exists())


class ForkBaseTest(Tmp):
    def origin(self):
        src = self.root / "workshop" / "123"
        self.write(src / "About" / "About.xml", "<name>원본</name>")
        self.write(src / "Defs" / "a.xml", "<def/>")
        return src

    def test_base_is_kept_apart_from_edits(self):
        dev = self.root / "dev"
        d = fork.fork("test-civ", self.origin(), "123", "모드", 100, dev_root=dev)
        b = fork.base_dir(d)
        self.assertEqual(b, dev / "test-civ" / settings.FORK_BASES / "모드")
        self.write(d / "Defs" / "a.xml", "<def 고침/>")
        self.assertEqual((b / "Defs" / "a.xml").read_text(encoding="utf-8"), "<def/>")
        self.assertEqual(fork.verify_base(d), [])
        self.assertEqual(fork.list_forks("test-civ", dev), [d])  # .bases 는 수정본으로 세지 않는다
        (b / "Defs" / "a.xml").write_text("변조", encoding="utf-8")
        self.assertEqual(len(fork.verify_base(d)), 1)
        self.assertEqual(journal.recent("test-civ", 1)[0]["action"], "fork")

    def test_failed_fork_leaves_neither(self):
        dev = self.root / "dev"
        real = backup._copy_tree
        calls = []

        def second_fails(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise OSError("디스크 가득")
            return real(src, dst)

        with Patch(backup, "_copy_tree", second_fails):
            with self.assertRaises(OSError):
                fork.fork("test-civ", self.origin(), "123", "모드", 1, dev_root=dev)
        self.assertFalse((dev / "test-civ" / "모드").exists())
        self.assertFalse((dev / "test-civ" / settings.FORK_BASES / "모드").exists())

    def test_leftover_base_is_refused(self):
        dev = self.root / "dev"
        (dev / "test-civ" / settings.FORK_BASES / "모드").mkdir(parents=True)
        with self.assertRaises(fork.ForkError):
            fork.fork("test-civ", self.origin(), "123", "모드", 1, dev_root=dev)
        self.assertFalse((dev / "test-civ" / "모드").exists())

    def test_old_fork_without_base(self):
        d = self.root / "dev" / "test-civ" / "옛것"
        self.write(d / settings.FORK_META, json.dumps({"origin_workshop_id": "1"}))
        self.assertIsNone(fork.base_dir(d))
        self.assertEqual(len(fork.verify_base(d)), 1)

    def test_link_and_unlink_are_journaled(self):
        d = fork.fork("test-civ", self.origin(), "123", "모드", 1, dev_root=self.root / "dev")
        lnk = fork.link(d, self.root / "Mods")
        fork.unlink(lnk)
        self.assertEqual([e["action"] for e in journal.recent("test-civ", 2)], ["unlink", "link"])


class GmLogTest(Tmp):
    def test_log_command(self):
        import contextlib
        import io
        import gm
        journal.record("write_state", "test-civ", reason="모드 켜기")
        journal.record("restore", "test-civ", ok=False, error="실행 중")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gm.main(["log", "test-civ"])
        out = buf.getvalue().splitlines()
        self.assertEqual(rc, 0)
        self.assertIn("restore", out[0])
        self.assertIn("[FAIL] 실행 중", out[0])
        self.assertIn("모드 켜기", out[1])

    def test_cp949_console_does_not_crash(self):
        # 남의 PC 콘솔을 흉내 낸다. 줄표(—)는 CP949 에 없다
        journal.record("restore", "test-civ", ok=False, error="실행 중 — 종료 후")
        gm_py = Path(__file__).resolve().parent.parent / "tools" / "gm.py"
        env = {**os.environ, "PYTHONIOENCODING": "cp949"}
        naive = subprocess.run([sys.executable, "-c", "print('—')"], env=env, capture_output=True)
        self.assertNotEqual(naive.returncode, 0)  # 막지 않으면 이 한 글자로 죽는다
        r = subprocess.run([sys.executable, str(gm_py), "log"], env=env, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr.decode("cp949", "replace"))
        self.assertIn("[FAIL]", r.stdout.decode("cp949"))


if __name__ == "__main__":
    unittest.main()
