"""문명 6: %LOCALAPPDATA%\\Firaxis Games\\Sid Meier's Civilization VI\\Mods.sqlite (2026-11-29 실측).

- 켜짐 상태는 '모드 구성'(ModGroups)마다 ModGroupItems.Disabled 로 있다. 게임이 쓰는 것은 Selected=1 인 구성 하나다.
- 식별자는 ModId(GUID). ModRowId 는 게임이 다시 스캔하면 바뀔 수 있어 밖으로 내보내지 않는다.
- 로드 순서는 사용자가 정하지 않는다(modinfo 의 LoadOrder) → active 는 정렬해 비교한다.
- 어느 구성에도 없는 모드(새로 받은 것)는 켜짐/꺼짐을 DB 가 말하지 않는다. "미정"으로 두고, 켤 때만 항목을 만든다.
"""

from __future__ import annotations

import re
from pathlib import Path

from core import adapter, safeio
from core.adapter import OTHER, Mod, State

WORKSHOP_RE = re.compile(r"workshop/content/289070/(\d+)/", re.I)
LOCALES = ("ko_KR", "en_US")      # 이름을 찾는 순서


class Civ6Error(adapter.AdapterError):
    pass


TAG_RE = re.compile(r"^LOC_(.+?)(?:_MOD)?(?:_TITLE|_NAME)?$")


def pretty_tag(v: str) -> str:
    """번역을 못 찾은 LOC_ 태그를 읽을 수 있게. 공식 DLC 이름은 이 DB 가 아니라 게임 폴더 번역 파일에 있다."""
    m = TAG_RE.match(v or "")
    return m.group(1).replace("_", " ").title() if m else v


def _source(path: str | None) -> tuple[str, str | None]:
    p = (path or "").replace("\\", "/")
    m = WORKSHOP_RE.search(p)
    if m:
        return "workshop", m.group(1)
    if p.startswith("../"):
        return "official", None   # 본편·DLC·시나리오. 게임 폴더 기준 상대 경로
    return "local", None


WONDER, NATURE, CIV, UNIT, BUILDING, RESOURCE, MAP, RULE, UI, ART, TEXT, SCENARIO, EXPANSION = KINDS = (
    "불가사의", "자연경관", "문명·지도자", "유닛", "건물·특수지구", "자원·시설", "지도", "규칙 조정", "화면·편의", "그래픽·소리",
    "번역", "시나리오·게임 모드", "확장팩")
# 공식 콘텐츠는 게임 폴더 기준 상대 경로라 이름으로 가른다. 여기 안 걸리면 문명·지도자 팩이다(실측 42개)
OFFICIAL_KINDS = [(re.compile(r"/Expansion\d", re.I), EXPANSION), (re.compile(r"Scenario|Tutorial|Mode[^/]*/|TreeRandomizer", re.I), SCENARIO),
                  (re.compile(r"/ScoutCat/", re.I), UNIT), (re.compile(r"/VikingsLandmarks/", re.I), NATURE)]
FILE_RE = re.compile(r"<File\b[^>]*>([^<]+)</File>")
ACTION_RE = re.compile(r"<(AddUserInterfaces|UserInterface|ReplaceUIScript|ImportFiles|UpdateArt|UpdateAudio|UpdateDatabase|UpdateText"
                       r"|AddGameplayScripts|GameplayScripts|UpdateIcons|UpdateColors)\b")
COMMENT_RE = {".xml": re.compile(r"<!--.*?-->", re.S), ".sql": re.compile(r"--[^\n]*|/\*.*?\*/", re.S)}
XML_TABLE_RE = re.compile(r"<(\w+)>\s*(?=<(?:Row|Replace)\b)(.*?)</\1>", re.S)
SQL_INSERT_RE = re.compile(r"\b(?:INSERT\s+(?:OR\s+\w+\s+)?|REPLACE\s+)INTO\s+[\"'`\[]?(\w+)([^;]*)", re.I)
# XML 은 값이 참인지까지 본다. SQL 은 값의 자리를 세기 어려워 그 칸을 채우는지만 본다
FLAG_XML = r"\b%s\s*=\s*[\"'](?:true|1)[\"']|<%s>\s*(?:true|1)\s*<"


def table_rows(text: str, suffix: str) -> dict[str, str]:
    """표 이름 → 그 표에 넣는 줄들의 글. 줄을 지우거나 고치는 것(Update·Delete)은 세지 않는다."""
    text = COMMENT_RE[suffix].sub("", text)
    out: dict[str, str] = {}
    for name, body in (SQL_INSERT_RE if suffix == ".sql" else XML_TABLE_RE).findall(text):
        out[name] = out.get(name, "") + body
    return out


def _flag(body: str, col: str, suffix: str) -> bool:
    return bool(re.search(rf"\b{col}\b" if suffix == ".sql" else FLAG_XML % (col, col), body, re.I))


def kind_of_modinfo(path: Path) -> str | None:
    """modinfo 가 부르는 파일이 무엇을 '새로 넣는지'로 정한다. 여럿이면 앞의 것이 대표다(불가사의에 딸린 유닛 등)."""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    acts = set(ACTION_RE.findall(text))
    tables: set[str] = set()
    wonder = nature = False
    for name in dict.fromkeys(f.strip().replace("\\", "/") for f in FILE_RE.findall(text)):
        f = path.parent / name
        suffix = f.suffix.lower()
        if suffix not in COMMENT_RE or not f.is_file():
            continue
        rows = table_rows(f.read_text(encoding="utf-8-sig", errors="replace"), suffix)
        tables |= rows.keys()
        wonder |= _flag(rows.get("Buildings", ""), "IsWonder", suffix)
        nature |= _flag(rows.get("Features", ""), "NaturalWonder", suffix)
    if wonder:
        return WONDER
    if tables & {"Civilizations", "Leaders"}:
        return CIV
    if "Maps" in tables:
        return MAP
    if nature:
        return NATURE
    for names, kind in (({"Units"}, UNIT), ({"Buildings", "Districts"}, BUILDING), ({"Resources", "Improvements"}, RESOURCE)):
        if tables & names:
            return kind
    if acts & {"AddUserInterfaces", "UserInterface", "ReplaceUIScript"}:
        return UI
    db, art = "UpdateDatabase" in acts, acts & {"UpdateArt", "UpdateAudio", "UpdateIcons", "UpdateColors"}
    if db and acts & {"AddGameplayScripts", "GameplayScripts"}:
        return RULE
    if art and not db:
        return ART
    if "ImportFiles" in acts:      # 게임의 화면 파일을 통째로 갈아 끼우는 방식
        return UI
    if db or acts & {"AddGameplayScripts", "GameplayScripts"}:
        return RULE
    return TEXT if "UpdateText" in acts else None


class Civ6Adapter(adapter.GameAdapter):
    KINDS = (*KINDS, OTHER)

    def auto_kind(self, m: Mod) -> str | None:
        if m.source == "official":
            p = m.path.as_posix()
            return next((k for rx, k in OFFICIAL_KINDS if rx.search(p)), CIV)
        return kind_of_modinfo(m.path)

    def details(self, m: Mod):
        from . import civ6_detail
        return civ6_detail.detail(self, m)

    def db(self) -> Path:
        return self.game.config_files[0]

    def state_files(self) -> list[Path]:
        return [self.db()]

    def normalize(self, s: State) -> State:
        return State(sorted(dict.fromkeys(s.active)), dict(s.extra))

    @staticmethod
    def _selected(c) -> tuple[int, str]:
        rows = c.execute("select ModGroupRowId, Name from ModGroups where Selected=1").fetchall()
        if len(rows) != 1:
            raise Civ6Error(f"선택된 모드 구성이 {len(rows)}개다(1개여야 한다). 게임에서 모드 구성을 하나 골라 주세요")
        return rows[0]

    @staticmethod
    def _ids(c) -> dict[str, int]:
        rows = c.execute("select ModId, ModRowId from Mods").fetchall()
        ids = dict(rows)
        if len(ids) != len(rows):
            raise Civ6Error("같은 ModId 가 둘 이상이다 — 어느 쪽을 켤지 정할 수 없다")
        return ids

    @staticmethod
    def _name_tags(c) -> dict[int, str]:
        """이름이 LOC_ 태그인 모드(공식 DLC 등) — 게임 공식 한국어 이름을 찾는 열쇠."""
        return {r: v for r, v in c.execute("select ModRowId, Value from ModProperties where Name='Name'")
                if isinstance(v, str) and v.startswith("LOC_")}

    def _names(self, c) -> dict[int, str]:
        props = dict(c.execute("select ModRowId, Value from ModProperties where Name='Name'"))
        loc = {}
        for row, tag, locale, text in c.execute("select ModRowId, Tag, Locale, Text from LocalizedText"):
            loc.setdefault((row, tag), {})[locale] = text
        out = {}
        for row, v in props.items():
            texts = loc.get((row, v), {})
            out[row] = next((texts[lc] for lc in LOCALES if texts.get(lc)), None) or pretty_tag(v)
        return out

    def list_mods(self) -> list[Mod]:
        with safeio.sqlite_ro(self.db()) as c:
            gid, _ = self._selected(c)
            disabled = dict(c.execute("select ModRowId, Disabled from ModGroupItems where ModGroupRowId=?", (gid,)))
            names = self._names(c)
            tags = self._name_tags(c)
            out = []
            for row, mod_id, path in c.execute(
                    "select m.ModRowId, m.ModId, s.Path from Mods m left join ScannedFiles s using(ScannedFileRowId) order by m.ModRowId"):
                src, wid = _source(path)
                enabled = None if row not in disabled else not disabled[row]
                extra = {"enabled": enabled}
                if row in tags:
                    extra["name_tag"] = tags[row]
                out.append(Mod(id=mod_id, title=names.get(row), source=src, path=Path(path or ""), workshop_id=wid,
                               extra=extra))
        return sorted(out, key=lambda m: (m.source, (m.title or "").lower()))  # 로드 순서가 없으니 보기 좋게

    def read_state(self) -> State:
        with safeio.sqlite_ro(self.db()) as c:
            gid, name = self._selected(c)
            ids = self._ids(c)
            rows = {r: d for r, d in c.execute("select ModRowId, Disabled from ModGroupItems where ModGroupRowId=?", (gid,))}
        by_row = {r: i for i, r in ids.items()}
        active = [by_row[r] for r, d in rows.items() if not d and r in by_row]
        unlisted = [i for i, r in ids.items() if r not in rows]
        # 구성을 바꾸거나 게임이 새 모드를 항목에 넣으면 extra 가 달라져 "읽은 뒤 바뀜"으로 잡힌다
        return self.normalize(State(active, {"group": [gid, name], "unlisted": sorted(unlisted)}))

    def _write_state(self, new: State) -> None:
        want = set(new.active)
        with safeio.sqlite_tx(self.db()) as c:
            gid, _ = self._selected(c)
            ids = self._ids(c)
            unknown = sorted(want - ids.keys())
            if unknown:
                raise Civ6Error(f"DB 에 없는 모드: {', '.join(unknown)}")
            for mod_id, row in ids.items():
                on = mod_id in want
                cur = c.execute("select Disabled from ModGroupItems where ModGroupRowId=? and ModRowId=?", (gid, row)).fetchone()
                if cur is None:
                    if on:
                        c.execute("insert into ModGroupItems(ModGroupRowId, ModRowId, Disabled) values (?, ?, 0)", (gid, row))
                    # 끄려는 미정 모드는 그대로 둔다. 게임이 정할 일을 대신 정하지 않는다
                elif bool(cur[0]) == on:
                    c.execute("update ModGroupItems set Disabled=? where ModGroupRowId=? and ModRowId=?", (0 if on else 1, gid, row))
