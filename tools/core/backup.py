"""백업: backups/<slug>/<시각>/ 에 복사하고 manifest.json 에 원래 경로·크기·sha256 을 적는다.

junction·심볼릭 링크는 따라 들어가지 않는다. 따라가면 dev/ 사본이나 다른 게임 폴더까지 백업에 섞인다.
SQLite 파일은 백업 API 로 복사하고 되돌린다(safeio). 런처가 쓰는 중이어도 한 시점이 온전히 담긴다.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from . import catalog, journal, lock, paths, running, safeio, settings


class BackupError(RuntimeError):
    pass


def is_link(p: Path) -> bool:
    return p.is_symlink() or os.path.isjunction(p)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_file(src: Path, dst: Path) -> dict:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if safeio.is_sqlite(src):
        safeio.sqlite_snapshot(src, dst)
        extra = {"sqlite": True}
    else:
        shutil.copy2(src, dst)
        extra = {}
    return {"size": dst.stat().st_size, "sha256": _sha256(dst), **extra}


def _copy_tree(src: Path, dst: Path) -> tuple[list[dict], list[str]]:
    files, skipped = [], []
    dst.mkdir(parents=True, exist_ok=True)
    for root, dirs, names in os.walk(src):
        r = Path(root)
        for d in list(dirs):
            if is_link(r / d):
                skipped.append((r / d).relative_to(src).as_posix())
                dirs.remove(d)
        for n in names:
            f = r / n
            rel = f.relative_to(src).as_posix()
            if is_link(f):
                skipped.append(rel)
                continue
            files.append({"path": rel, **_copy_file(f, dst / rel)})
    return files, skipped


def _new_dir(slug: str) -> Path:
    base = paths.backups_root() / slug
    stamp = time.strftime(settings.BACKUP_STAMP)
    d, n = base / stamp, 1
    while d.exists():
        d, n = base / f"{stamp}-{n}", n + 1
    d.mkdir(parents=True)
    return d


def create(slug: str, sources: list[Path], reason: str, keep: bool = False) -> Path:
    out = _new_dir(slug)
    items = []
    try:
        for i, src in enumerate(Path(s) for s in sources):
            stored = f"{i:02d}_{src.name}"
            if not src.exists():
                items.append({"src": str(src), "stored": stored, "kind": "missing"})
            elif src.is_dir():
                files, skipped = _copy_tree(src, out / stored)
                items.append({"src": str(src), "stored": stored, "kind": "dir", "files": files, "skipped_links": skipped})
            else:
                items.append({"src": str(src), "stored": stored, "kind": "file", "files": [{"path": "", **_copy_file(src, out / stored)}]})
    except Exception:
        shutil.rmtree(out, ignore_errors=True)  # 반쯤 된 백업을 남기지 않는다
        raise
    manifest = {"slug": slug, "created": time.strftime("%Y-%m-%d %H:%M:%S"), "created_ts": time.time(),
                "reason": reason, "keep": keep, "items": items}
    safeio.write_text_atomic(out / settings.MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
    journal.record("backup", slug, reason=reason, dir=out, items=[i["src"] for i in items])
    return out


def read_manifest(d: Path) -> dict:
    return json.loads((Path(d) / settings.MANIFEST).read_text(encoding="utf-8"))


def _stored_path(d: Path, item: dict, f: dict) -> Path:
    base = Path(d) / item["stored"]
    return base / f["path"] if f["path"] else base


def verify(d: Path) -> list[str]:
    """문제 목록. 비어 있으면 백업이 온전하다."""
    problems = []
    for item in read_manifest(d).get("items", []):
        for f in item.get("files", []):
            p = _stored_path(d, item, f)
            if not p.exists():
                problems.append(f"없음: {p}")
            elif p.stat().st_size != f["size"] or _sha256(p) != f["sha256"]:
                problems.append(f"내용 다름: {p}")
    return problems


def list_backups(slug: str) -> list[Path]:
    """최신이 먼저. manifest 가 없는 폴더는 백업으로 치지 않는다(지우지도 않는다)."""
    base = paths.backups_root() / slug
    if not base.exists():
        return []
    ds = [d for d in base.iterdir() if (d / settings.MANIFEST).exists()]
    return sorted(ds, key=lambda d: (_manifest_or_none(d) or {}).get("created_ts", 0), reverse=True)


def _manifest_or_none(d: Path) -> dict | None:
    # manifest 하나가 깨졌다고 목록 전체가 죽으면 안 된다. 깨진 것은 목록 끝에 남겨 보여 준다
    try:
        return read_manifest(d)
    except (OSError, ValueError):
        return None


def prune(slug: str, keep_n: int = settings.BACKUP_KEEP) -> list[Path]:
    removed = []
    # 읽지 못하는 백업은 보존 표시인지 알 수 없으니 지우지 않는다
    normal = [d for d in list_backups(slug) if (m := _manifest_or_none(d)) is not None and not m.get("keep")]
    for d in normal[keep_n:]:
        shutil.rmtree(d)
        removed.append(d)
    if removed:
        journal.record("prune", slug, removed=removed)
    return removed


def _clear_keep_links(d: Path) -> bool:
    """d 안의 일반 파일·폴더를 지운다. 링크는 남긴다. 링크가 남았으면 True."""
    kept = False
    for e in os.scandir(d):
        p = Path(e.path)
        if is_link(p):
            kept = True
        elif e.is_dir():
            if _clear_keep_links(p):
                kept = True
            else:
                os.rmdir(p)
        else:
            os.unlink(p)
    return kept


def _same(a, b) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _restore_file(stored: Path, f: dict, target: Path) -> None:
    if f.get("sqlite") and target.exists():
        safeio.sqlite_restore(stored, target)
    else:
        safeio.copy_atomic(stored, target)


def restore(d: Path, yes: bool = False, exe: list[str] | None = None, only: list[Path] | None = None) -> dict:
    """yes=False 면 계획만 돌려준다. yes=True 면 잠금 → 실행 중 거부 → 검증 → 현재 상태 백업 → 되돌리기.

    exe: 실행 중인지 볼 프로세스. None 이면 catalog.json 에서 찾는다(모르는 게임이면 복원하지 않는다).
    only: 이 경로의 항목만 되돌린다. 어댑터가 쓰기 실패 뒤 상태 파일만 되돌릴 때 세이브까지 다시 깔지 않으려고.
    """
    d = Path(d)
    m = read_manifest(d)
    items = [i for i in m["items"] if only is None or any(_same(i["src"], o) for o in only)]
    plan = []
    for item in items:
        if item["kind"] == "missing":
            plan.append((item["src"], "백업 당시 없었음 · 지금 것은 그대로 둔다"))
        else:
            plan.append((item["src"], f"{item['kind']} {len(item.get('files', []))}개 파일로 되돌림"))
    result = {"plan": plan, "pre_backup": None}
    if not yes:
        return result
    slug = m["slug"]
    with lock.game_lock(slug):
        try:
            if exe is None:
                exe = catalog.game(slug).exe
            running.ensure_stopped(slug, exe)
            problems = verify(d)
            if problems:
                raise BackupError("백업이 온전하지 않아 복원하지 않는다: " + "; ".join(problems[:5]))
            srcs = [Path(i["src"]) for i in items if i["kind"] != "missing"]
            result["pre_backup"] = create(slug, srcs, f"복원 전 자동 ({d.name})")
            for item in items:
                src = Path(item["src"])
                if item["kind"] == "file":
                    _restore_file(_stored_path(d, item, item["files"][0]), item["files"][0], src)
                elif item["kind"] == "dir":
                    if src.exists():
                        _clear_keep_links(src)
                    for f in item["files"]:
                        _restore_file(_stored_path(d, item, f), f, src / f["path"])
        except Exception as e:
            journal.record("restore", slug, ok=False, dir=d, error=str(e))
            raise
    journal.record("restore", slug, dir=d, pre_backup=result["pre_backup"], items=[i["src"] for i in items])
    return result
