"""문명 6 모드가 무엇을 넣고 바꾸는지 읽는다(읽기만).

.modinfo 가 부르는 XML·SQL 에서, 아는 표에 새로 넣는 줄은 '추가', UPDATE 하는 표는 '바꾸는 규칙'으로 적는다.
SQL 은 실행하지 않고 글로만 읽는다 — SELECT 로 만들어 넣는 줄은 첫 이름만 알 수 있다.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from core import safeio
from core.details import Detail, Group
from translate import civ6 as text
from translate import names

# 표 → (그 줄의 이름 칸, 값의 머리말, 보여 줄 갈래)
TABLES = {
    "Civilizations": ("CivilizationType", "CIVILIZATION_", "문명"), "Leaders": ("LeaderType", "LEADER_", "지도자"),
    "Buildings": ("BuildingType", "BUILDING_", "건물"), "Districts": ("DistrictType", "DISTRICT_", "특수지구"),
    "Units": ("UnitType", "UNIT_", "유닛"), "Improvements": ("ImprovementType", "IMPROVEMENT_", "시설"),
    "Resources": ("ResourceType", "RESOURCE_", "자원"), "Features": ("FeatureType", "FEATURE_", "지형지물"),
    "Policies": ("PolicyType", "POLICY_", "정책 카드"), "Projects": ("ProjectType", "PROJECT_", "프로젝트"),
    "Technologies": ("TechnologyType", "TECH_", "기술"), "Civics": ("CivicType", "CIVIC_", "사회 제도"),
    "Beliefs": ("BeliefType", "BELIEF_", "종교 교리"), "Governments": ("GovernmentType", "GOVERNMENT_", "정부"),
    "Governors": ("GovernorType", "GOVERNOR_", "총독"), "UnitPromotions": ("UnitPromotionType", "PROMOTION_", "유닛 승급"),
    "GreatPersonIndividuals": ("GreatPersonIndividualType", "GREAT_PERSON_", "위인"),
}
WONDER, NATURE = "불가사의", "자연경관"
ORDER = [WONDER, NATURE, *(t[2] for t in TABLES.values()), "지도"]
# UPDATE 로 고치는 표의 이름. 여기 없으면 갈래를 말하지 않고 '그 밖의 규칙'으로 센다
RULES = {"GlobalParameters": "전체 규칙 수치", "Maps": "지도 크기·설정", "Eras": "시대", "GameSpeeds": "게임 속도",
         "Modifiers": "효과", "ModifierArguments": "효과 수치", "Terrains": "지형", "Yields": "산출량",
         "Resource_ValidTerrains": "자원 배치", "MajorStartingUnits": "시작 유닛", "StartBiasTerrains": "시작 위치",
         **{t: v[2] for t, v in TABLES.items()}}
COMMENT = {".xml": re.compile(r"<!--.*?-->", re.S), ".sql": re.compile(r"--[^\n]*|/\*.*?\*/", re.S)}
XML_TABLE = re.compile(r"<(\w+)>\s*(?=<(?:Row|Replace|Update|Delete)\b)(.*?)</\1>", re.S)
SQL_INSERT = re.compile(r"\b(?:INSERT\s+(?:OR\s+\w+\s+)?|REPLACE\s+)INTO\s+[\"'`\[]?(\w+)[\"'`\]]?", re.I)
SQL_UPDATE = re.compile(r"\bUPDATE\s+(?:OR\s+\w+\s+)?[\"'`\[]?(\w+)[\"'`\]]?\s+SET\b", re.I)
MARKUP = re.compile(r"\[[^\]]*\]|\{[^}]*\}")


def clean(s: str) -> str:
    s = re.sub(r"\[NEWLINE\]", "\n", s, flags=re.I)
    s = re.sub(r"\[ICON_BULLET\]", "• ", s, flags=re.I)
    lines = [re.sub(r"[ \t]+", " ", x).strip() for x in MARKUP.sub("", s).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _tuples(s: str) -> list[list[str]]:
    """VALUES 뒤 (…), (…) → 값 목록. 문자열은 따옴표를 벗기고, 숫자·NULL 은 글 그대로(자리가 밀리지 않게).

    문자열은 "…" 로도 쓴다(실측). 문장이 끝나는 ; 에서 멈춘다 — 문자열 안의 ; 와 헷갈리지 않게 여기서 센다.
    """
    out, cur, buf, depth, i = [], [], "", 0, 0
    while i < len(s):
        c = s[i]
        if s.startswith("--", i):
            i = s.find("\n", i) if "\n" in s[i:] else len(s)
            continue
        if s.startswith("/*", i):
            i = s.find("*/", i) + 2 if "*/" in s[i:] else len(s)
            continue
        if c == ";" and not depth:
            break
        if c in "'\"" and depth:
            j = i + 1
            while j < len(s) and (s[j] != c or s[j + 1:j + 2] == c):
                j += 2 if s[j] == c else 1
            buf += s[i + 1:j].replace(c * 2, c)
            i = j + 1
            continue
        if c == "(":
            depth += 1
            if depth > 1:
                buf += c
        elif c == ")" and depth:
            depth -= 1
            if depth:
                buf += c
            else:
                out.append([x.strip() for x in cur + [buf]])
                cur, buf = [], ""
        elif c == "," and depth == 1:
            cur.append(buf)
            buf = ""
        elif depth:
            buf += c
        i += 1
    return out


def sql_rows(body: str, first: str, prefix: str) -> list[dict[str, str]]:
    m = re.match(r"\s*\(([^)]*)\)\s*(.*)", body, re.S)
    cols = [c.strip(" \t\r\n\"'`[]") for c in m.group(1).split(",")] if m else []
    rest = m.group(2) if m else body
    v = re.match(r"\s*VALUES\b(.*)", rest, re.I | re.S)
    if v and cols:
        return [dict(zip(cols, t)) for t in _tuples(v.group(1)) if len(t) == len(cols)]
    rest = rest.split(";", 1)[0]
    # 게임에 있는 것을 베껴 만드는 꼴: SELECT 'BUILDING_X', …, IsWonder FROM Buildings WHERE …
    sel = re.match(r"\s*SELECT\s+(?:DISTINCT\s+)?(.*?)\bFROM\b", rest, re.I | re.S)
    if sel and cols:
        t = _tuples(f"({sel.group(1)})")
        if t and len(t[0]) == len(cols):
            return [dict(zip(cols, t[0]))]
    hit = re.search(rf"['\"]({re.escape(prefix)}\w+)['\"]", rest) if prefix else None
    return [{first: hit.group(1)}] if hit else []


def xml_rows(body: str) -> list[dict[str, str]]:
    out = []
    for _tag, attrs, inner in text.ROW_RE.findall(body):
        row = dict(re.findall(r"<(\w+)>\s*([^<]*?)\s*</\1>", inner or ""))
        row.update((k, a or b) for k, a, b in re.findall(r"(\w+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", attrs))
        out.append(row)
    return out


def read_tables(src: str, suffix: str) -> tuple[list[tuple[str, dict[str, str]]], set[str]]:
    """(새로 넣는 줄들 [(표, 칸)], 고치는 표들). 아는 표만."""
    src = COMMENT[suffix].sub("", src)
    rows, changed = [], set()
    if suffix == ".sql":
        found = [(m.group(1), src[m.end():]) for m in SQL_INSERT.finditer(src)]
    else:
        found = XML_TABLE.findall(src)
    for name, body in found:
        if suffix == ".xml" and re.search(r"<(?:Update|Delete)\b", body):
            changed.add(name)
        if name == "Maps":
            first, prefix = "File", ""
        elif name in TABLES:
            first, prefix, _ = TABLES[name]
        else:
            continue
        rows += [(name, r) for r in (sql_rows(body, first, prefix) if suffix == ".sql" else xml_rows(body))]
    if suffix == ".sql":
        changed |= set(SQL_UPDATE.findall(src))
    return rows, changed


def _flag(row: dict[str, str], col: str) -> bool:
    """값이 참이거나, 게임의 불가사의에서 그 칸을 그대로 베낀 것(SELECT …, IsWonder, … FROM Buildings)."""
    return (row.get(col) or "").strip().lower() in ("1", "true", col.lower())


def _sql_texts(s: str) -> list[tuple[str, str, str]]:
    out = []
    for m in SQL_INSERT.finditer(s):
        if m.group(1).lower() not in ("localizedtext", "basegametext"):
            continue
        for r in sql_rows(s[m.end():], "Tag", "LOC_"):
            r = {k.lower(): v for k, v in r.items()}
            if r.get("tag") and r.get("text"):
                out.append((r["tag"], r.get("language") or "en_US", r["text"]))
    return out


def _texts(files: list[Path]) -> list[dict[str, str]]:
    by: dict[str, dict[str, str]] = {}
    for f in files:
        s = text._read(f)
        for tag, lang, t in (_sql_texts(s) if f.suffix.lower() == ".sql" else text.parse_xml(s)[0]):
            by.setdefault(lang, {})[tag] = t
    return [by[lang] for lang in ("ko_KR", "en_US") if lang in by]


def _pretty(type_: str, prefix: str) -> str:
    return type_.removeprefix(prefix).replace("_", " ").title()


def _name(row: dict[str, str], type_: str, prefix: str, books: list[dict[str, str]]) -> str:
    given = row.get("Name") or ""
    for tag in (given, f"LOC_{type_}_NAME"):
        for b in books:
            s = clean(b.get(tag, ""))
            if s:
                return s
    if given and not given.startswith("LOC_") and clean(given):
        return clean(given)
    return _pretty(type_, prefix)


def _properties(ad, m) -> dict[str, str]:
    """게임이 읽어 둔 만든이·설명(번역 태그는 풀어서). 한국어 → 영어 → 아무 언어."""
    with safeio.sqlite_ro(ad.db()) as c:
        row = c.execute("select ModRowId from Mods where ModId=?", (m.id,)).fetchone()
        if row is None:
            return {}
        props = {k: v for k, v in c.execute("select Name, Value from ModProperties where ModRowId=?", row) if isinstance(v, str)}
        loc: dict[str, dict[str, str]] = {}
        for tag, lang, t in c.execute("select Tag, Locale, Text from LocalizedText where ModRowId=?", row):
            loc.setdefault(tag, {})[lang] = t
    out = {}
    for k, v in props.items():
        t = loc.get(v, {})
        v = t.get("ko_KR") or t.get("en_US") or next(iter(t.values()), None) or v
        out[k] = "" if re.fullmatch(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+", v) else clean(v)   # 못 푼 태그는 보여 주지 않는다
    return out


def detail(ad, m) -> Detail:
    props = _properties(ad, m)
    d = Detail(author=(props.get("Authors") or props.get("Author") or "").strip(" ,"), original=props.get("Description") or props.get("Teaser") or "")
    p = Path(m.path)
    if m.source == "official" or not p.is_file():
        return d
    src = text._read(p).lstrip("\ufeff")
    try:
        root = ET.fromstring(src)
        _id, _n, files = text.modinfo(p)
    except ET.ParseError:
        d.notes.append("모드 정보 파일(.modinfo)의 형식이 깨져 내용을 읽지 못했습니다")
        return d
    d.version = root.get("version") or ""
    for x in root.findall("Dependencies/Mod"):
        d.needs.append((x.get("id") or "", x.get("title") or x.get("id") or ""))
    books = _texts(files) + [names.official_tags(ad.game)]
    found: dict[str, dict[str, None]] = {}
    changed: set[str] = set()
    for f in files:
        rows, ch = read_tables(text._read(f), f.suffix.lower())
        changed |= ch
        for table, row in rows:
            if table == "Maps":
                label, name = "지도", _name(row, Path(row.get("File") or "").stem, "", books)
            else:
                col, prefix, label = TABLES[table]
                t = row.get(col) or ""
                if not re.fullmatch(r"[A-Za-z0-9_]*[A-Za-z0-9]", t):   # 이름을 이어 붙여 만드는 SQL(PROJECT_REMOVE_ || …)
                    continue
                if table == "Buildings" and _flag(row, "IsWonder"):
                    label = WONDER
                if table == "Features" and _flag(row, "NaturalWonder"):
                    label = NATURE
                name = _name(row, t, prefix, books)
            if name:
                found.setdefault(label, {})[name] = None
    for name in found.get(WONDER, {}):          # 불가사의에 딸린 같은 이름의 내부 건물은 한 번만 보여 준다
        found.get("건물", {}).pop(name, None)
    d.groups = [Group(k, added=list(found[k])) for k in ORDER if found.get(k)]
    known = list(dict.fromkeys(RULES[t] for t in RULES if t in changed))
    if known:
        d.notes.append("게임의 원래 규칙을 고침: " + ", ".join(known))
    elif changed:
        d.notes.append(f"게임의 원래 규칙을 고침(표 {len(changed)}개)")
    _actions(d, root)
    return d


def _actions(d: Detail, root) -> None:
    def files(*tags, suffix=None):
        out = {(f.text or "").strip() for t in tags for a in root.iter(t) for f in a.iter("File")}
        return {f for f in out if f and (suffix is None or f.lower().endswith(suffix))}

    n = len(files("AddUserInterfaces", "UserInterface", suffix=".xml"))
    if n:
        d.notes.append(f"화면을 {n}개 추가함")
    over = {(x.text or "").strip() for a in root.iter("ReplaceUIScript") for x in a.iter("LuaContext")}
    if over:
        d.notes.append("게임 화면의 동작을 바꿈: " + ", ".join(sorted(over)))
    n = len(files("ImportFiles", suffix=(".lua", ".xml")))
    if n:
        d.notes.append(f"게임이 읽을 화면·스크립트 파일 {n}개를 넣거나 갈아 끼움")
    n = len(files("AddGameplayScripts", "GameplayScripts", suffix=".lua"))
    if n:
        d.notes.append(f"게임이 도는 동안 실행되는 스크립트 {n}개")
    if next(root.iter("UpdateArt"), None) is not None:
        d.notes.append("모형·그림을 넣음")
    if next(root.iter("UpdateAudio"), None) is not None:
        d.notes.append("소리를 넣음")
