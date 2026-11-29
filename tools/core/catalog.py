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
            ph = {**ph, "steam_common": str(lib / "steamapps" / "common")}

    def ex(name):
        return [paths.expand(t, ph) for t in e.get(name, [])]

    return Game(appid=appid, slug=e.get("slug", appid), meta=e.get("meta", ""), exe=list(e.get("exe", [])),
                local_mod_dirs=ex("local_mod_dirs"), config_files=ex("config_files"),
                save_dirs=ex("save_dirs"), raw=e)
