"""모드 상세: 무엇을 넣고 바꾸는 모드인지 (2026-12-31 사용자 요청).

- 자동(Detail): 어댑터 details() 가 모드 파일을 읽어 만든다. 만든이·추가하는 것·제작자 설명 원문.
- 써 넣은 한국어 설명(Info): %APPDATA%\\게임관리\\descriptions\\<게임>.json. 사용자 PC 는 Claude Code 가 모드 파일을 읽고 쓴다
  (gm.py info-import). 쓸 때의 창작마당 업데이트 시각을 같이 적어, 모드가 그 뒤 바뀌었으면 옛 판 기준이라고 알린다.
게임 파일은 읽기만 한다.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import paths, safeio, settings
from .adapter import AdapterError, Mod


@dataclass
class Group:
    """한 갈래(건물·법률 …)에서 새로 넣는 것과, 게임에 있던 것을 바꾸는 것. 이름은 알아볼 수 있는 말로."""
    label: str
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)


@dataclass
class Detail:
    author: str = ""
    version: str = ""
    game_version: str = ""
    original: str = ""                       # 제작자가 쓴 설명 원문
    groups: list[Group] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)      # 갈래로 못 담는 것(화면 파일 3개를 바꿈 …)
    needs: list[tuple[str, str]] = field(default_factory=list)   # (모드 id, 제작자가 적은 이름)


@dataclass(frozen=True)
class Info:
    text: str
    effects: tuple[str, ...] = ()
    updated: int | None = None               # 쓸 때의 창작마당 업데이트 시각


class InfoError(AdapterError):
    pass


def path(slug: str) -> Path:
    return paths.app_home() / settings.DESCRIPTIONS_DIR / f"{slug}.json"


def load(slug: str) -> dict[str, Info]:
    """파일이 없거나 깨졌으면 빈 것 — 자동 정보만 보이면 된다. 항목 하나가 이상하면 그것만 뺀다."""
    try:
        items = json.loads(path(slug).read_text(encoding="utf-8"))["mods"].items()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    out = {}
    for k, v in items:
        try:
            out[k] = _info(v)
        except InfoError:
            continue
    return out


def _info(v) -> Info:
    if not isinstance(v, dict) or not isinstance(v.get("text"), str) or not v["text"].strip():
        raise InfoError("설명(text)이 비어 있습니다")
    eff = v.get("effects") or []
    if not isinstance(eff, list) or not all(isinstance(x, str) for x in eff):
        raise InfoError("적용되는 것(effects)은 글 목록이어야 합니다")
    up = v.get("updated")
    return Info(v["text"].strip(), tuple(x.strip() for x in eff if x.strip()), up if isinstance(up, int) else None)


def save(slug: str, new: dict[str, dict], updated: dict[str, int | None]) -> int:
    """{모드 id: {"text", "effects"}} 를 기존 것에 더한다. 하나라도 형식이 틀리면 아무것도 쓰지 않는다."""
    add = {}
    for k, v in new.items():
        try:
            i = _info(v)
        except InfoError as e:
            raise InfoError(f"{k}: {e}")
        add[k] = Info(i.text, i.effects, updated.get(k))
    cur = load(slug)
    p = path(slug)
    if p.exists() and not cur:
        safeio.copy_atomic(p, p.with_suffix(".json.broken"))   # 못 읽은 파일을 말없이 덮어쓰지 않는다
    after = {**cur, **add}
    safeio.write_text_atomic(p, json.dumps({"version": 1, "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "mods": {
        k: {"text": i.text, "effects": list(i.effects), "updated": i.updated} for k, i in sorted(after.items())}},
        ensure_ascii=False, indent=1))
    return len(add)


def workshop_updated(mods: list[Mod], appid: str) -> dict[str, int]:
    """모드 id → 창작마당 업데이트 시각(Steam 이 받아 둔 기록). 파일 시각은 다시 받기만 해도 바뀌어 쓰지 않는다."""
    import vdf
    out: dict[str, int] = {}
    seen: dict[Path, dict] = {}
    for m in mods:
        if not m.workshop_id:
            continue
        content = next((p for p in Path(m.path).parents if p.name == "content"), None)
        if content is None:
            continue
        acf = content.parent / f"appworkshop_{appid}.acf"
        if acf not in seen:
            try:
                data = vdf.loads(acf.read_text(encoding="utf-8", errors="replace"))
                seen[acf] = data["AppWorkshop"]["WorkshopItemsInstalled"]
            except (OSError, ValueError, KeyError, TypeError):
                seen[acf] = {}
        try:
            out[m.id] = int(seen[acf][m.workshop_id]["timeupdated"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def is_stale(info: Info, updated: int | None) -> bool:
    """설명을 쓴 뒤 모드가 업데이트됐나. 어느 쪽 시각이든 모르면 아니라고 본다(모르는 것을 경고하지 않는다)."""
    return info.updated is not None and updated is not None and updated > info.updated
