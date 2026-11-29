"""모드 프리셋: 이름 붙인 모드 묶음(2026-11-29 사용자 요청).

프리셋 = 이름 + 공유 코드(share.encode) + 저장 시각. 묶음을 따로 표현하지 않고 공유 코드를 그대로 담는다 —
적용은 공유 코드와 같은 길(share.plan → write_state)이라 미리 보기·없는 모드 받기·백업·실행 중 거부가 그대로 따라온다.
저장: %APPDATA%\\게임관리\\presets\\<게임>.json (safeio, 같은 이름은 덮어쓴다).
파일이 깨져도 프로그램이 죽지 않게 읽기는 빈 목록으로 물러난다(깨진 파일은 덮어쓰기 전에 .broken 으로 남긴다).
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import paths, safeio, settings, share


class PresetError(ValueError):
    pass


@dataclass
class Preset:
    name: str
    code: str
    saved: str          # "YYYY-MM-DD HH:MM"

    def count(self) -> int:
        """코드에 담긴 모드 수(창작마당 항목·로컬 모드)."""
        try:
            return len(share.decode(self.code).items)
        except share.ShareError:
            return 0


def path(slug: str) -> Path:
    return paths.app_home() / settings.PRESETS_DIR / f"{slug}.json"


def load(slug: str) -> list[Preset]:
    p = path(slug)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        out = [Preset(str(x["name"]), str(x["code"]), str(x.get("saved", ""))) for x in data.get("presets", [])]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    return sorted(out, key=lambda x: x.name.lower())


def _write(slug: str, items: list[Preset]) -> None:
    p = path(slug)
    if p.exists():
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            safeio.copy_atomic(p, p.with_suffix(".json.broken"))   # 못 읽는 파일을 말없이 덮어쓰지 않는다
    body = {"version": 1, "presets": [asdict(x) for x in sorted(items, key=lambda x: x.name.lower())]}
    safeio.write_text_atomic(p, json.dumps(body, ensure_ascii=False, indent=1))


def _clean_name(name: str) -> str:
    n = " ".join((name or "").split())
    if not n:
        raise PresetError("프리셋 이름을 적어 주세요.")
    if len(n) > settings.PRESET_NAME_MAX:
        raise PresetError(f"프리셋 이름은 {settings.PRESET_NAME_MAX}자까지입니다.")
    return n


def save(slug: str, name: str, code: str, now=time.localtime) -> Preset:
    """저장(같은 이름이면 덮어쓴다). 코드는 저장 전에 읽어 보고, 다른 게임 코드는 받지 않는다."""
    name = _clean_name(name)
    shared = share.decode(code)          # 깨진 코드면 ShareError
    if shared.slug != slug:
        raise PresetError(f"다른 게임의 코드입니다(코드: {shared.slug}, 지금 고른 게임: {slug}).")
    code = share.CODE_RE.search("".join(code.split())).group(0)   # 앞뒤 글은 버리고 코드만
    pr = Preset(name, code, time.strftime("%Y-%m-%d %H:%M", now()))
    items = [x for x in load(slug) if x.name != name] + [pr]
    _write(slug, items)
    return pr


def delete(slug: str, name: str) -> bool:
    items = load(slug)
    rest = [x for x in items if x.name != name]
    if len(rest) == len(items):
        return False
    _write(slug, rest)
    return True


def get(slug: str, name: str) -> Preset | None:
    return next((x for x in load(slug) if x.name == name), None)
