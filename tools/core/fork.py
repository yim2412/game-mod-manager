"""수정본: 창작마당 모드를 dev/<slug>/<이름>/ 으로 복사하고, 게임 모드 폴더에 junction 을 건다."""

from __future__ import annotations

import _winapi
import json
import os
import re
import time
from pathlib import Path

from . import backup, paths, settings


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
    dest = (dev_root or paths.DEV_ROOT) / slug / safe_name(name or title or workshop_id)
    if dest.exists():
        raise ForkError(f"이미 있다: {dest}")
    files, skipped = backup._copy_tree(src, dest)
    meta = {"origin_workshop_id": workshop_id, "origin_title": title, "origin_updated": origin_updated,
            "forked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "files": len(files), "skipped_links": skipped}
    (dest / settings.FORK_META).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest


def read_meta(dev_dir: Path) -> dict:
    return json.loads((Path(dev_dir) / settings.FORK_META).read_text(encoding="utf-8"))


def list_forks(slug: str, dev_root: Path | None = None) -> list[Path]:
    base = (dev_root or paths.DEV_ROOT) / slug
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


def link(dev_dir: Path, mod_dir: Path) -> Path:
    dev_dir, mod_dir = Path(dev_dir).resolve(), Path(mod_dir)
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


def unlink(lnk: Path) -> None:
    lnk = Path(lnk)
    if not os.path.isjunction(lnk):
        # 일반 폴더를 rmtree 하면 내용이 지워진다. 링크가 아니면 손대지 않는다.
        raise ForkError(f"junction 이 아니라 지우지 않는다: {lnk}")
    os.rmdir(lnk)  # 링크만 지운다. 대상은 그대로다
