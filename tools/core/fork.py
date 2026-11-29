"""수정본: 창작마당 모드를 dev/<slug>/<이름>/ 으로 복사하고, 게임 모드 폴더에 junction 을 건다."""

from __future__ import annotations

import _winapi
import json
import os
import re
import shutil
import time
from pathlib import Path

from . import backup, journal, lock, paths, safeio, settings


class ForkError(RuntimeError):
    pass


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name: str) -> str:
    s = _BAD.sub("_", name).strip(" .")
    return s or "mod"


def fork(slug: str, src: Path, workshop_id: str, title: str | None, origin_updated: int | None,
         name: str | None = None, dev_root: Path | None = None) -> Path:
    src = Path(src)
    if not src.is_dir():
        raise ForkError(f"원본 폴더가 없다: {src}")
    root = (dev_root or paths.dev_root()) / slug
    dest = root / safe_name(name or title or workshop_id)
    base = root / settings.FORK_BASES / dest.name
    if dest.exists():
        raise ForkError(f"이미 있다: {dest}")
    if base.exists():
        raise ForkError(f"기준 원본 자리가 이미 차 있다(지난 수정본의 흔적?): {base}")
    with lock.game_lock(slug):
        try:
            # 고치기 전 원본을 따로 둔다. 원본이 업데이트되면 기준·수정본·새 원본으로 3-way 합치기를 하려면 이게 있어야 한다.
            # 사본을 고친 뒤에는 되살릴 수 없으니 만들 때 남긴다
            base_files, _ = backup._copy_tree(src, base)
            files, skipped = backup._copy_tree(src, dest)
            meta = {"origin_workshop_id": workshop_id, "origin_title": title, "origin_updated": origin_updated,
                    "forked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "files": len(files), "skipped_links": skipped,
                    "base": f"{settings.FORK_BASES}/{dest.name}", "base_files": base_files}
            safeio.write_text_atomic(dest / settings.FORK_META, json.dumps(meta, ensure_ascii=False, indent=2))
        except BaseException:
            shutil.rmtree(dest, ignore_errors=True)
            shutil.rmtree(base, ignore_errors=True)
            raise
    journal.record("fork", slug, workshop_id=workshop_id, title=title, dir=dest, base=base)
    return dest


def base_dir(dev_dir: Path) -> Path | None:
    rel = read_meta(dev_dir).get("base")
    return Path(dev_dir).parent / rel if rel else None  # 기준 원본을 남기기 전(묶음 1 이전)에 만든 수정본은 None


def verify_base(dev_dir: Path) -> list[str]:
    """기준 원본이 만들 때 그대로인지. 비어 있으면 온전하다."""
    b = base_dir(dev_dir)
    if b is None:
        return ["기준 원본이 기록돼 있지 않다"]
    problems = []
    for f in read_meta(dev_dir).get("base_files", []):
        p = b / f["path"]
        if not p.is_file():
            problems.append(f"없음: {p}")
        elif p.stat().st_size != f["size"] or backup._sha256(p) != f["sha256"]:
            problems.append(f"내용 다름: {p}")
    return problems


def read_meta(dev_dir: Path) -> dict:
    return json.loads((Path(dev_dir) / settings.FORK_META).read_text(encoding="utf-8"))


def list_forks(slug: str, dev_root: Path | None = None) -> list[Path]:
    base = (dev_root or paths.dev_root()) / slug
    if not base.exists():
        return []
    return sorted(d for d in base.iterdir() if (d / settings.FORK_META).exists())


def is_stale(dev_dir: Path, current_updated: int | None) -> bool:
    """원본이 사본을 만든 뒤 업데이트됐으면 True. 어느 쪽이든 시각을 모르면 False."""
    base = read_meta(dev_dir).get("origin_updated")
    return base is not None and current_updated is not None and current_updated > base


def link_target(lnk: Path) -> Path:
    # readlink 는 junction 대상을 \\?\C:\... 로 돌려준다. 그대로 비교하면 같은 곳도 다르게 보인다.
    t = os.readlink(lnk)
    return Path(t[4:] if t.startswith("\\\\?\\") else t)


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def link(dev_dir: Path, mod_dir: Path, slug: str | None = None) -> Path:
    dev_dir, mod_dir = Path(dev_dir).resolve(), Path(mod_dir)
    slug = slug or dev_dir.parent.name
    with lock.game_lock(slug):
        lnk = _link(dev_dir, mod_dir)
    journal.record("link", slug, link=lnk, target=dev_dir)
    return lnk


def _link(dev_dir: Path, mod_dir: Path) -> Path:
    lnk = mod_dir / dev_dir.name
    if os.path.isjunction(lnk):
        if _same(link_target(lnk), dev_dir):
            return lnk
        raise ForkError(f"다른 곳을 가리키는 링크가 이미 있다: {lnk} -> {link_target(lnk)}")
    if lnk.exists():
        raise ForkError(f"같은 이름의 진짜 폴더가 있어 덮지 않는다: {lnk}")
    mod_dir.mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(str(dev_dir), str(lnk))
    return lnk


def unlink(lnk: Path, slug: str | None = None) -> None:
    lnk = Path(lnk)
    if not os.path.isjunction(lnk):
        # 일반 폴더를 rmtree 하면 내용이 지워진다. 링크가 아니면 손대지 않는다.
        raise ForkError(f"junction 이 아니라 지우지 않는다: {lnk}")
    slug = slug or link_target(lnk).parent.name
    with lock.game_lock(slug):
        target = link_target(lnk)
        os.rmdir(lnk)  # 링크만 지운다. 대상은 그대로다
    journal.record("unlink", slug, link=lnk, target=target)
