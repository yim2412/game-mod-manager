"""모드 이름을 한국어로 보기(사용자가 원한 것, 2026-11-29 — 모드 내용이 아니라 목록의 이름).

- 번역 기억을 그대로 쓴다: Memory(<게임>, "_names"), 키 = 모드 id, 원문 = 지금 이름. 모드가 이름을 바꾸면 그것만 다시.
- 문명 6 공식 DLC 처럼 이름이 LOC_ 태그면 게임에 들어 있는 공식 한국어를 쓴다(번역하지 않는다).
- 이미 한국어인 이름은 그대로.
- 채우는 길: 사용자 PC 는 Claude Code 가 대화로(gm.py names-export/import), 다른 사람은 프로그램의 [이름 번역](번역기).
"""

from __future__ import annotations

from pathlib import Path

from core import catalog

from . import engine, games, tokens
from .memory import Memory
from .paradox_yml import Entry
from .victoria3 import is_korean

NAMES_KEY = "_names"
SRC_LANG = "auto"   # 이름은 영어·중국어·러시아어 등이 섞여 있다


def memory(game: catalog.Game) -> Memory:
    return Memory(game.slug, NAMES_KEY)


def official_tags(game: catalog.Game) -> dict[str, str]:
    """게임 공식 번역의 (태그 → 한국어). 지금은 문명 6만(빅토리아 3 모드 이름은 태그가 아니다)."""
    if game.slug != "civ6" and game.raw.get("text_format") != "civ6":
        return {}
    d = games.loc_dir(game)
    if d is None:
        return {}
    from . import civ6, glossary
    fs = glossary._civ6_files(d)
    if not fs:
        return {}

    def build():
        out = {}
        for f in fs:
            rows, _bad = civ6.parse_xml(f.read_text(encoding="utf-8-sig", errors="replace"))
            out.update({t: x for t, lg, x in rows if lg == "ko_KR" and t.endswith(("_TITLE", "_NAME"))})
        return out

    # 게임 파일 전체를 읽으면 2초 넘게 걸린다(실측) — 게임이 바뀔 때만 다시
    return glossary._cached(f"{game.slug}_tags_ko", f"{len(fs)}:{max(f.stat().st_mtime_ns for f in fs)}", build)


def entries(mods, official: dict[str, str] | None = None) -> dict[str, Entry]:
    """번역할 이름: 이름이 있고, 한국어가 아니고, 공식 한국어 이름을 **실제로 찾은** 것이 아닌 것.

    처음엔 이름이 LOC_ 태그면 다 뺐다 — 창작마당 모드 70개도 태그 이름이라 공식에서 못 찾고 영어로 남았다(실측).
    """
    official = official or {}
    out = {}
    for m in mods:
        t = (m.title or "").strip()
        tag = (getattr(m, "extra", None) or {}).get("name_tag")
        if t and not is_korean(t) and not (tag and official.get(tag)):
            out[m.id] = Entry(m.id, "", t)
    return out


def korean_names(game: catalog.Game, mods, official: dict[str, str] | None = None) -> dict[str, str]:
    """모드 id → 보여 줄 한국어 이름(있는 것만)."""
    mem = memory(game)
    official = official_tags(game) if official is None else official
    out = {}
    for m in mods:
        tag = (getattr(m, "extra", None) or {}).get("name_tag")
        if tag and official.get(tag):
            out[m.id] = official[tag]
            continue
        ko = mem.done(m.id, (m.title or "").strip())
        if ko:
            out[m.id] = ko
    return out


def plan(game: catalog.Game, mods):
    """보낼 이름들(기억에 없는 것만). 이름의 [1.15] 같은 꼬리표는 기호로 지킨다."""
    return engine.make_plan(SRC_LANG, entries(mods, official_tags(game)), memory(game), pattern=games.for_game(game).pattern)


def translate(game: catalog.Game, mods, provider, progress=None, stop=None, sleep=None):
    p = plan(game, mods)
    kw = {} if sleep is None else {"sleep": sleep}
    gl = games.glossary_for(game, "english" if game.slug != "civ6" else "en_US")
    return engine.run(p, provider, memory(game), gl, progress=progress, stop=stop, **kw)
