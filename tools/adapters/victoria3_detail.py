"""빅토리아 3 모드가 무엇을 넣고 바꾸는지 읽는다(읽기만).

common/<폴더>/*.txt 의 맨 바깥 `이름 = {` 이 항목 하나다. 게임 본편의 같은 폴더에 그 이름이 있으면 '바꿈', 없으면 '추가'.
`REPLACE:이름`·`INJECT:이름` 처럼 머리말이 붙기도 한다(REPLACE_OR_CREATE 가 흔하다 — 실제로 있는지는 본편을 보고 정한다).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from core.details import Detail, Group
from translate import games
from translate import victoria3 as text

# 보여 줄 갈래. 여기 없는 폴더(script_values·scripted_effects …)는 모드 내부 부품이라 이름을 늘어놓지 않는다
LABELS = {
    "buildings": "건물", "building_groups": "건물 분류", "production_methods": "생산 방식", "company_types": "회사", "goods": "상품",
    "prestige_goods": "명품", "technology": "기술", "laws": "법률", "institutions": "제도", "decrees": "칙령", "decisions": "결정",
    "journal_entries": "일지", "diplomatic_actions": "외교 행동", "diplomatic_plays": "외교전", "treaty_articles": "조약 조항",
    "mobilization_options": "동원 선택지", "combat_unit_types": "부대 종류", "cultures": "문화", "religions": "종교",
    "discrimination_traits": "문화 특성", "ideologies": "이념", "interest_groups": "이익집단", "political_movements": "정치 운동",
    "parties": "정당", "pop_types": "직업", "pop_needs": "인구 수요", "country_definitions": "국가", "country_formation": "국가 성립",
    "state_traits": "지역 특성", "strait_definitions": "해협", "game_rules": "게임 규칙(새 게임 설정)", "amendments": "헌법 수정안",
    "power_bloc_principles": "세력권 원칙", "ai_strategies": "AI 전략", "character_traits": "인물 특성",
    "character_interactions": "인물 상호작용", "commander_orders": "지휘관 명령", "harvest_condition_types": "작황",
    "alert_types": "알림", "company_charter_types": "회사 특허장", "subject_types": "종속국 종류",
}
KEY_RE = re.compile(r"^(?:[A-Z_]+:)?([A-Za-z0-9_.\-]+)\s*=\s*\{", re.M)
COMMENT_RE = re.compile(r"#[^\n]*")
REF_RE = re.compile(r"\$([A-Za-z0-9_.\-]+)\$")
MARKUP_RE = re.compile(r"\[[^\]]*\]|#!|#[A-Za-z_;]+ |@[A-Za-z_]+!|\$[^$]*\$")
LANGS = ("korean", "english")


def _keys(folder: Path) -> list[str]:
    out: dict[str, None] = {}
    for f in sorted(folder.rglob("*.txt")):
        for k in KEY_RE.findall(COMMENT_RE.sub("", f.read_text(encoding="utf-8-sig", errors="replace"))):
            out[k] = None
    return list(out)


@lru_cache(maxsize=128)
def _base_keys(folder: Path) -> frozenset[str]:
    return frozenset(_keys(folder)) if folder.is_dir() else frozenset()


@lru_cache(maxsize=2)
def _base_texts(root: Path) -> dict[str, str]:
    """본편의 한국어 문구. 처음 한 번만 읽는다."""
    es, _ = text._read(text._files_by_lang(root).get("korean", []))
    return {k: e.text for k, e in es.items()}


def _texts(folder: Path) -> list[dict[str, str]]:
    by = text._files_by_lang(folder)
    return [{k: e.text for k, e in text._read(by[lang])[0].items()} for lang in LANGS if lang in by]


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", MARKUP_RE.sub("", s.replace("\\n", " ").replace('\\"', '"'))).strip()


def _name(key: str, books: list[dict[str, str]]) -> str:
    for k, b in ((k, b) for k in (key, f"rule_{key}") for b in books):      # 게임 규칙의 이름은 rule_ 이 붙는다
        s = b.get(k)
        if s:
            # 이름이 다른 이름을 가리키기도 한다($building_x$) — 한 번만 따라간다
            s = clean(REF_RE.sub(lambda m: next((x[m.group(1)] for x in books if m.group(1) in x), ""), s))
            if s:
                return s
    return key


def _count(folder: Path, *suffixes: str) -> int:
    return sum(1 for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in suffixes) if folder.is_dir() else 0


def detail(game, m) -> Detail:
    root = Path(m.path)
    d = Detail()
    try:
        meta = json.loads((root / ".metadata" / "metadata.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        meta = {}
    if isinstance(meta, dict):
        d.version = str(meta.get("version") or "")
        d.game_version = str(meta.get("supported_game_version") or "")
        d.original = str(meta.get("short_description") or "").strip()
        for r in meta.get("relationships") or []:
            if isinstance(r, dict) and r.get("rel_type") == "dependency":
                d.needs.append((str(r.get("id") or ""), str(r.get("display_name") or r.get("id") or "")))
    loc = games.loc_dir(game)
    base = loc.parent if loc is not None else None
    found = {x.name.lower(): x for x in (root / "common").iterdir() if x.is_dir()} if (root / "common").is_dir() else {}
    shown = {label: _keys(found[n]) for n, label in LABELS.items() if n in found}
    books = _texts(root) + ([_base_texts(base)] if base is not None and any(shown.values()) else [])
    for n, label in LABELS.items():
        keys = shown.get(label)
        if not keys:
            continue
        have = _base_keys(base / "common" / n) if base is not None else frozenset()
        g = Group(label)
        for k in keys:
            to, name = g.changed if k in have else g.added, _name(k, books)
            if name not in to:                 # 이름이 같은 생산 방식이 여럿이다(수확 공구)
                to.append(name)
        d.groups.append(g)
    if d.groups and base is None:
        d.notes.append("게임 본편 파일을 찾지 못해 새로 넣는 것과 바꾸는 것을 가르지 못했습니다")
    _notes(d, root, base, found)
    return d


def _notes(d: Detail, root: Path, base: Path | None, common: dict[str, Path]) -> None:
    gui = [f.relative_to(root) for f in (root / "gui").rglob("*.gui")] if (root / "gui").is_dir() else []
    if gui:
        over = sum(1 for f in gui if base is not None and (base / f).is_file())
        d.notes.append(f"화면 파일 {len(gui)}개" + (f"(그중 {over}개는 게임의 원래 화면을 갈아 끼움)" if over else "(새로 넣음)"))
    n = _count(root / "events", ".txt")
    if n:
        d.notes.append(f"이벤트 파일 {n}개")
    if _count(root / "map_data", ".txt", ".png", ".bmp"):
        d.notes.append("지도 데이터(지역·자원)를 바꿈")
    if "history" in common and _count(common["history"], ".txt"):
        d.notes.append("새 게임을 시작할 때의 설정을 바꿈")
    if "defines" in common and _count(common["defines"], ".txt"):
        d.notes.append("게임의 기본 수치(defines)를 바꿈")
    if "on_actions" in common and _count(common["on_actions"], ".txt"):
        d.notes.append("게임이 도는 동안 자동으로 실행되는 스크립트가 있음")
    n = _count(root / "gfx", ".dds", ".png", ".mesh", ".tga")
    if n:
        d.notes.append(f"그림·모형 {n}개")
    if not d.groups and not d.notes:
        by = text._files_by_lang(root)
        if "korean" in by:
            n = len(text._read(by["korean"])[0])
            d.notes.append(f"한국어 문구 {n:,}개")
        elif (root / ".metadata" / "common").is_dir():       # 실측: 만든이가 폴더를 한 칸 안쪽에 넣어 올린 모드
            d.notes.append("모드 파일이 .metadata 폴더 안에 들어 있음(게임이 모드 내용을 읽는 자리가 아님)")
        elif not any(f.is_file() and ".metadata" not in f.parts for f in root.rglob("*")):
            d.notes.append("내용이 비어 있음(정보 파일만 있음)")
