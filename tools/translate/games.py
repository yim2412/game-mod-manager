"""게임마다 다른 번역 규칙(문구 읽기·쓰기 모듈, 기호 규칙, 공식 용어집, 모드 경로 모양)을 한 곳에.

프로그램 화면(apps/gamemgr/translation.py)과 명령(gm.py tr-*)이 같은 표를 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core import catalog, paths

from . import civ6, glossary, tokens, victoria3


@dataclass(frozen=True)
class GameText:
    module: object          # read_mod · to_translate · write_translation_mod · PREFIX
    pattern: object         # 기호 규칙
    load_glossary: object   # (slug, 공식 폴더, 원문 언어) → 용어집
    is_mod_path: object     # Mod.path 가 읽을 수 있는 모드인지(빅토리아 3: 폴더, 문명 6: .modinfo 파일)


GAMES = {
    "victoria3": GameText(victoria3, tokens.PARADOX, glossary.load_paradox, lambda p: p.is_dir()),
    "civ6": GameText(civ6, tokens.CIV6, glossary.load_civ6, lambda p: p.is_file() and p.suffix.lower() == ".modinfo"),
}


def for_game(game: catalog.Game) -> GameText:
    # 테스트가 다른 slug 로 같은 게임을 흉내 낼 수 있게, 모르는 slug 는 catalog 의 text_format(기본 빅토리아 3)
    return GAMES.get(game.slug) or GAMES[game.raw.get("text_format", "victoria3")]


def loc_dir(game: catalog.Game) -> Path | None:
    """게임의 공식 번역 폴더(용어집 재료). 없으면 None — 용어집 없이도 번역은 된다."""
    t = game.raw.get("localization_dir")
    if not t:
        return None
    ph = paths.placeholders()
    lib = paths.steam_library_of(game.appid)
    if lib is not None:
        ph = {**ph, "steam_common": str(lib / "steamapps" / "common")}
    p = paths.expand(t, ph)
    return p if p.is_dir() else None


def glossary_for(game: catalog.Game, src_lang: str | None) -> dict[str, str]:
    d = loc_dir(game)
    return for_game(game).load_glossary(game.slug, d, src_lang) if d and src_lang else {}
