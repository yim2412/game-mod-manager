"""catalog.json 읽기. slug 로도 appid 로도 찾는다."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import paths


@dataclass
class Game:
    appid: str
    slug: str
    meta: str = ""
    exe: list[str] = field(default_factory=list)
    local_mod_dirs: list[Path] = field(default_factory=list)
    config_files: list[Path] = field(default_factory=list)
    save_dirs: list[Path] = field(default_factory=list)
    dirs: dict[str, list[Path]] = field(default_factory=dict)   # 어댑터가 쓰는 그 밖의 경로(catalog 의 "dirs", 펼친 것)
    raw: dict = field(default_factory=dict)


class UnknownGame(KeyError):
    pass


def load(path: Path | None = None) -> dict:
    return json.loads((path or paths.CATALOG).read_text(encoding="utf-8"))


def no_mods(cat: dict) -> set[str]:
    return {k for k in cat.get("anticheat_no_mods", {}) if not k.startswith("_")}


def game(key: str, cat: dict | None = None, ph: dict[str, str] | None = None) -> Game:
    cat = cat if cat is not None else load()
    games = cat.get("games", {})
    appid = key if key in games else next((a for a, e in games.items() if e.get("slug") == key), None)
    if appid is None:
        raise UnknownGame(f"catalog.json 에 없는 게임: {key}")
    e = games[appid]
    if ph is None:
        ph = paths.placeholders()
        lib = paths.steam_library_of(appid)
        if lib is not None:
            # {steam_common} 은 그 게임이 깔린 라이브러리 기준이다(첫 라이브러리가 아닐 수 있다)
            ph = {**ph, "steam_common": str(lib / "steamapps" / "common"),
                  "steam_workshop": str(lib / "steamapps" / "workshop" / "content" / appid)}

    def ex(name):
        return [paths.expand(t, ph) for t in e.get(name, [])]

    return Game(appid=appid, slug=e.get("slug", appid), meta=e.get("meta", ""), exe=list(e.get("exe", [])),
                local_mod_dirs=ex("local_mod_dirs"), config_files=ex("config_files"),
                save_dirs=ex("save_dirs"), raw=e,
                dirs={k: _expand_some(v, ph) for k, v in (e.get("dirs") or {}).items()})


def _expand_some(templates, ph) -> list[Path]:
    """못 펼치는 경로(Steam 라이브러리를 못 찾아 {steam_workshop} 이 없는 등)는 건너뛴다 — 게임 목록 전체가 죽지 않게."""
    out = []
    for t in templates:
        try:
            out.append(paths.expand(t, ph))
        except KeyError:
            continue
    return out
