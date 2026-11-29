"""게임관리 명령 입구.

    python tools/gm.py backup  <slug> [--reason 이유] [--keep]
    python tools/gm.py backups <slug>                 # 목록 + 검증
    python tools/gm.py restore <백업폴더> [--yes]      # 기본은 미리 보기
    python tools/gm.py prune   <slug> [--keep-n N]
    python tools/gm.py fork    <slug> <창작마당ID> [--name 이름]
    python tools/gm.py link    <slug> <dev 폴더 이름>
    python tools/gm.py unlink  <slug> <dev 폴더 이름>
    python tools/gm.py status  <slug>
    python tools/gm.py log     [slug] [-n 20]         # 최근 변경 기록
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scan_games  # noqa: E402
from core import backup, catalog, fork, journal, lock, paths, running, safeio, settings  # noqa: E402


def _game(slug: str) -> catalog.Game:
    cat = catalog.load()
    # 안티치트 게임은 games 에 항목이 없으므로, 찾기 전에 먼저 거른다
    if slug in catalog.no_mods(cat):
        raise SystemExit(f"[FAIL] {slug} ({cat['anticheat_no_mods'][slug]}) 는 안티치트 목록에 있어 다루지 않는다")
    return catalog.game(slug, cat)


def _mod_dir(g: catalog.Game) -> Path:
    if not g.local_mod_dirs:
        raise SystemExit(f"[FAIL] {g.slug} 는 catalog.json 에 local_mod_dirs 가 없다")
    return g.local_mod_dirs[0]


def _find_workshop(appid: str, wid: str) -> tuple[Path, dict]:
    steam = paths.steam_path()
    if steam is None:
        raise SystemExit("[FAIL] Steam 경로를 못 찾았다")
    for lib in scan_games.steam_libraries(steam):
        d = lib / "steamapps" / "workshop" / "content" / appid / wid
        if d.is_dir():
            items = {w["id"]: w for w in scan_games.workshop_items(lib, appid, catalog.game(appid).meta)}
            return d, items.get(wid, {})
    raise SystemExit(f"[FAIL] 창작마당 항목이 없다: {appid}/{wid}")


def cmd_backup(a):
    g = _game(a.slug)
    on = running.is_running(g.exe)
    if on:
        print(f"[주의] 실행 중({', '.join(on)}). 백업은 하지만 쓰는 중인 파일이 섞일 수 있다")
    srcs = g.config_files + g.save_dirs
    if not srcs:
        raise SystemExit(f"[FAIL] {g.slug} 는 백업할 경로가 catalog.json 에 없다")
    d = backup.create(g.slug, srcs, a.reason or "수동", keep=a.keep)
    m = backup.read_manifest(d)
    n = sum(len(i.get("files", [])) for i in m["items"])
    missing = [i["src"] for i in m["items"] if i["kind"] == "missing"]
    print(f"[OK] 백업 {d} · 파일 {n}개")
    for s in missing:
        print(f"[정보] 없어서 건너뜀: {s}")
    return 0


def cmd_backups(a):
    ds = backup.list_backups(a.slug)
    if not ds:
        print("[정보] 백업 없음")
    ok = True
    for d in ds:
        m = backup.read_manifest(d)
        probs = backup.verify(d)
        ok = ok and not probs
        mark = "[OK]  " if not probs else "[FAIL]"
        print(f"{mark} {d.name}  {'keep ' if m.get('keep') else ''}{m.get('reason')}" + (f"  문제 {len(probs)}건" if probs else ""))
    return 0 if ok else 1


def cmd_restore(a):
    d = Path(a.dir)
    m = backup.read_manifest(d)
    g = _game(m["slug"])
    r = backup.restore(d, yes=a.yes, exe=g.exe)  # 실행 중 거부·잠금은 core 가 한다
    for src, what in r["plan"]:
        print(f"  {src}\n    → {what}")
    if a.yes:
        print(f"[OK] 복원함. 복원 전 상태 백업: {r['pre_backup']}")
    else:
        print("[정보] 미리 보기만 했다. 실제로 하려면 --yes")
    return 0


def cmd_prune(a):
    removed = backup.prune(a.slug, a.keep_n)
    print(f"[OK] {len(removed)}개 지움, 남은 백업 {len(backup.list_backups(a.slug))}개")
    return 0


def cmd_fork(a):
    g = _game(a.slug)
    src, info = _find_workshop(g.appid, a.workshop_id)
    d = fork.fork(g.slug, src, a.workshop_id, info.get("title"), info.get("timeupdated"), name=a.name)
    print(f"[OK] 수정본 {d}")
    print("[정보] 게임에 넣으려면: gm.py link", g.slug, d.name)
    return 0


def cmd_link(a):
    g = _game(a.slug)
    d = paths.DEV_ROOT / g.slug / a.name
    if not d.is_dir():  # 자작 모드는 FORK.json 이 없다
        raise SystemExit(f"[FAIL] dev 폴더가 없다: {d}")
    lnk = fork.link(d, _mod_dir(g), slug=g.slug)
    print(f"[OK] 링크 {lnk} → {d}")
    return 0


def cmd_unlink(a):
    g = _game(a.slug)
    fork.unlink(_mod_dir(g) / a.name, slug=g.slug)
    print("[OK] 링크만 지움. dev 폴더는 그대로다")
    return 0


def cmd_status(a):
    g = _game(a.slug)
    print(f"{g.slug} (appid {g.appid}) · 실행 중: {', '.join(running.is_running(g.exe)) or '아니오'}")
    for p in g.config_files + g.save_dirs:
        print(f"  {'있음' if p.exists() else '없음'}  {p}")
    print(f"  백업 {len(backup.list_backups(g.slug))}개 · 수정본 {len(fork.list_forks(g.slug))}개")
    return 0


def cmd_log(a):
    es = journal.recent(a.slug, a.n)
    if not es:
        print("[정보] 기록 없음")
    for e in es:
        mark = "" if e.get("ok", True) else "  [FAIL] " + str(e.get("error", ""))
        what = e.get("reason") or e.get("title") or e.get("dir") or ""
        print(f"{e.get('at')}  {e.get('slug')}  {e.get('action')}  {what}{mark}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="gm.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("backup"); s.add_argument("slug"); s.add_argument("--reason"); s.add_argument("--keep", action="store_true"); s.set_defaults(f=cmd_backup)
    s = sub.add_parser("backups"); s.add_argument("slug"); s.set_defaults(f=cmd_backups)
    s = sub.add_parser("restore"); s.add_argument("dir"); s.add_argument("--yes", action="store_true"); s.set_defaults(f=cmd_restore)
    s = sub.add_parser("prune"); s.add_argument("slug"); s.add_argument("--keep-n", type=int, default=settings.BACKUP_KEEP); s.set_defaults(f=cmd_prune)
    s = sub.add_parser("fork"); s.add_argument("slug"); s.add_argument("workshop_id"); s.add_argument("--name"); s.set_defaults(f=cmd_fork)
    s = sub.add_parser("link"); s.add_argument("slug"); s.add_argument("name"); s.set_defaults(f=cmd_link)
    s = sub.add_parser("unlink"); s.add_argument("slug"); s.add_argument("name"); s.set_defaults(f=cmd_unlink)
    s = sub.add_parser("status"); s.add_argument("slug"); s.set_defaults(f=cmd_status)
    s = sub.add_parser("log"); s.add_argument("slug", nargs="?"); s.add_argument("-n", type=int, default=20); s.set_defaults(f=cmd_log)
    a = p.parse_args(argv)
    try:
        return a.f(a)
    except (catalog.UnknownGame, fork.ForkError, backup.BackupError, running.GameRunning, lock.Locked,
            safeio.SafeIOError) as e:
        print(f"[FAIL] {e.args[0] if e.args else e}")
        return 1


if __name__ == "__main__":
    # 남의 PC 콘솔(CP949)은 줄표 같은 글자를 못 찍는다. 그 한 글자 때문에 명령 전체가 죽지 않게 한다
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="replace")
    sys.exit(main())
