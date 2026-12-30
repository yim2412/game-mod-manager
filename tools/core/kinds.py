"""모드 종류(불가사의·화면·지도 …). 한 모드에 대표 종류 하나 (2026-12-30 사용자 요청).

- 자동: 어댑터 auto_kind() 가 모드 파일을 읽어 정한다. 못 정하면 "기타".
- 직접 정함: %APPDATA%\\게임관리\\kinds\\<게임>.json {모드 id: 종류}. 언제나 자동보다 앞선다.
게임 설정 파일은 건드리지 않는다. 종류는 목록을 보고 고르기 위한 것일 뿐이다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import paths, safeio, settings
from .adapter import OTHER, AdapterError, Mod


class KindError(AdapterError):
    pass


@dataclass(frozen=True)
class Kind:
    name: str
    manual: bool = False


def path(slug: str) -> Path:
    return paths.app_home() / settings.KINDS_DIR / f"{slug}.json"


def load(slug: str) -> dict[str, str]:
    """직접 정한 것. 파일이 없거나 깨졌으면 빈 것 — 자동 분류로 보이면 된다."""
    try:
        data = json.loads(path(slug).read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data["kinds"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def set_kinds(ad, new: dict[str, str | None]) -> int:
    """{모드 id: 종류}. None 이면 직접 정한 것을 지워 자동으로 되돌린다. 바뀐 수를 돌려준다."""
    bad = sorted({v for v in new.values() if v is not None and v not in ad.KINDS})
    if bad:
        raise KindError(f"없는 종류입니다: {', '.join(bad)} (쓸 수 있는 것: {', '.join(ad.KINDS)})")
    cur = load(ad.slug)
    after = {**cur, **new}
    after = {k: v for k, v in after.items() if v is not None}
    n = sum(1 for k in new if cur.get(k) != after.get(k))
    if n:
        p = path(ad.slug)
        if p.exists() and not cur:
            safeio.copy_atomic(p, p.with_suffix(".json.broken"))   # 못 읽었거나 빈 파일. 말없이 덮어쓰지 않는다
        safeio.write_text_atomic(p, json.dumps({"version": 1, "kinds": dict(sorted(after.items()))},
                                               ensure_ascii=False, indent=1))
    return n


def resolve(ad, mods: list[Mod]) -> dict[str, Kind]:
    manual = load(ad.slug)
    out = {}
    for m in mods:
        if manual.get(m.id) in ad.KINDS:      # 종류 이름이 바뀐 옛 기록은 무시하고 자동으로
            out[m.id] = Kind(manual[m.id], True)
            continue
        try:
            k = ad.auto_kind(m)
        except (OSError, ValueError):         # 모드 하나를 못 읽어도 목록 전체가 죽으면 안 된다
            k = None
        out[m.id] = Kind(k if k in ad.KINDS else OTHER)
    return out


def counts(ad, resolved: dict[str, Kind]) -> list[tuple[str, int]]:
    """있는 종류만, 어댑터가 정한 차례로."""
    names = [k.name for k in resolved.values()]
    return [(k, names.count(k)) for k in ad.KINDS if k in names]
