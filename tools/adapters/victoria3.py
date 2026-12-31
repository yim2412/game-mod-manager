"""빅토리아 3: Paradox 런처 플레이셋(launcher-v2.sqlite) + 게임이 실제로 읽는 content_load.json (2026-11-29 실측).

- 사용자가 고른 것의 기준은 런처 DB 의 활성 플레이셋(playsets.isActive=1)이다. 런처는 '플레이'를 누를 때
  여기서 content_load.json 을 다시 만든다. 그래서 둘 다 쓴다. DB 를 먼저 쓰고 JSON 을 쓴다.
  JSON 에서 실패하면 write_state 가 상태 파일 둘 다를 백업으로 되돌린다(두 파일을 한 번에 원자적으로 쓸 수는 없다).
- 로드 순서가 뜻이 있다(뒤가 앞을 덮는다). 꺼져 있던 모드를 켜면 원래 자리에서 켠다 — 맨 뒤로 보내면 순서가 바뀐다.
- 식별자는 런처의 mods.id(UUID). 사람은 창작마당 번호로 고른다(find).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import adapter, safeio
from core.adapter import OTHER, Mod, State

CONTENT_LOAD = "content_load.json"
SOURCES = {"steam": "workshop", "local": "local"}


class Vic3Error(adapter.AdapterError):
    pass


ECON, WAR, POPS, MAP, AUTO, UI, PERF, TEXT, BASE = KINDS = (
    "경제·건설", "전쟁·외교", "인구·문화", "지도·역사", "자동화·편의", "화면", "성능", "번역", "기반(라이브러리)")
# 제작자가 붙인 태그(.metadata/metadata.json). 앞에서부터 처음 아는 것. Gameplay·Balance 처럼 뜻이 넓은 것은 넣지 않는다.
# 44개 중 35개는 태그가 비어 있어(2026-12-30 실측) 나머지는 폴더로 가른다
TAG_KINDS = {"ui": UI, "translation": TEXT, "utilities": BASE, "economy and buildings": ECON, "trade": ECON, "technologies": ECON,
             "warfare": WAR, "diplomacy": WAR, "pops": POPS, "culture": POPS, "map": MAP, "historical": MAP,
             "quality of life": AUTO}
# common/ 아래 무엇을 넣는지. 앞의 것이 먼저
COMMON_KINDS = [({"strait_definitions"}, MAP), ({"cultures", "discrimination_traits", "religions"}, POPS),
                ({"mobilization_options", "combat_unit_types", "diplomatic_actions", "diplomatic_plays"}, WAR),
                ({"scripted_buttons"}, AUTO),
                ({"buildings", "building_groups", "production_methods", "company_types", "goods", "technology"}, ECON)]

# 이름만 봐도 확실한 것. 화면 모드도 common/ 을 같이 넣어 폴더로는 안 갈린다(GORA UI)
TITLE_KINDS = [(re.compile(r"\bUI\b"), UI), (re.compile(r"\b(cpu|performance fix|optimi[sz]\w*)\b", re.I), PERF)]


def _folders(p: Path) -> set[str]:
    return {x.name.lower() for x in p.iterdir() if x.is_dir()} if p.is_dir() else set()


def kind_of_folder(p: Path, title: str = "") -> str | None:
    try:
        tags = json.loads((p / ".metadata" / "metadata.json").read_text(encoding="utf-8-sig")).get("tags") or []
    except (OSError, ValueError, AttributeError):
        tags = []
    hit = next((TAG_KINDS[t.lower()] for t in tags if isinstance(t, str) and t.lower() in TAG_KINDS), None)
    if hit:
        return hit
    top = {n for n in _folders(p) if not n.startswith(".")}
    if top == {"localization"}:
        return TEXT
    hit = next((k for rx, k in TITLE_KINDS if rx.search(title)), None)
    if hit:
        return hit
    if "gui" in top and "common" not in top:
        return UI
    if "map_data" in top:
        return MAP
    common = _folders(p / "common")
    return next((k for names, k in COMMON_KINDS if names & common), None)


class Victoria3Adapter(adapter.GameAdapter):
    KINDS = (*KINDS, OTHER)
    REORDER = True

    def auto_kind(self, m: Mod) -> str | None:
        return kind_of_folder(m.path, m.title or "")

    def details(self, m: Mod):
        from . import victoria3_detail
        return victoria3_detail.detail(self.game, m)

    def db(self) -> Path:
        return self.game.config_files[0]

    def content_load(self) -> Path:
        return self.db().parent / CONTENT_LOAD

    def state_files(self) -> list[Path]:
        return [self.db(), self.content_load()]

    @staticmethod
    def _playset(c) -> tuple[str, str]:
        rows = c.execute("select id, name from playsets where isActive=1 and isRemoved=0").fetchall()
        if len(rows) != 1:
            raise Vic3Error(f"활성 플레이셋이 {len(rows)}개다(1개여야 한다). 런처에서 플레이셋을 하나 골라 주세요")
        return rows[0]

    @staticmethod
    def _order(c, pid: str) -> list[list]:
        return [[m, bool(e)] for m, e in c.execute(
            "select modId, enabled from playsets_mods where playsetId=? order by position, rowid", (pid,))]

    def _loaded(self) -> list[str]:
        data = json.loads(self.content_load().read_text(encoding="utf-8-sig"))
        return [m.get("path", "") for m in data.get("enabledMods", [])]

    def list_mods(self) -> list[Mod]:
        loaded = {p.lower() for p in self._loaded()}
        with safeio.sqlite_ro(self.db()) as c:
            pid, _ = self._playset(c)
            order = self._order(c, pid)
            pos = {m: i for i, (m, _) in enumerate(order)}
            on = {m: e for m, e in order}
            out = []
            for mid, name, steam, path, status, source in c.execute(
                    "select id, displayName, steamId, dirPath, status, source from mods"):
                enabled = on.get(mid)
                note = None
                if enabled and (path or "").lower() not in loaded:
                    note = "런처에는 켜져 있지만 게임이 읽는 파일(content_load.json)에는 빠져 있음"
                elif enabled is False and (path or "").lower() in loaded:
                    note = "런처에는 꺼져 있지만 게임이 읽는 파일에는 들어 있음"
                out.append(Mod(id=mid, title=name, source=SOURCES.get(source, source or "?"), path=Path(path or ""),
                               workshop_id=steam or None,
                               extra={"enabled": enabled, "position": pos.get(mid), "status": status, "note": note}))
        return sorted(out, key=lambda m: (m.extra["position"] is None, m.extra["position"] or 0, (m.title or "").lower()))

    def read_state(self) -> State:
        loaded = self._loaded()
        with safeio.sqlite_ro(self.db()) as c:
            pid, name = self._playset(c)
            order = self._order(c, pid)
        # 런처가 순서·켜짐을 바꾸거나 content_load.json 을 다시 만들면 extra 가 달라져 "읽은 뒤 바뀜"으로 잡힌다
        return State([m for m, e in order if e], {"playset": [pid, name], "order": order, "content_load": loaded})

    def with_changes(self, cur: State, enable=(), disable=()) -> State:
        order = cur.extra.get("order", [[m, True] for m in cur.active])
        seq = [m for m, _ in order]
        on = {m for m, e in order if e} | set(enable)
        on -= set(disable)
        seq += [m for m in dict.fromkeys(enable) if m not in seq]  # 플레이셋에 없던 모드는 맨 뒤에
        return State([m for m in seq if m in on], dict(cur.extra))

    def with_order(self, s: State, order: list[str]) -> State:
        have = [m for m, _ in s.extra["order"]]
        if sorted(order) != sorted(have):
            raise Vic3Error("순서에 빠지거나 겹치거나 플레이셋에 없는 모드가 있습니다")
        on = set(s.active)
        active = [m for m in order if m in on] + [m for m in s.active if m not in set(have)]   # 새로 넣는 모드는 맨 뒤
        return State(active, {**s.extra, "want_order": list(order)})

    def written(self, new: State, got: State) -> bool:
        # 꺼진 모드만 옮기면 켜진 순서는 그대로라, 그것만 보면 안 써진 것을 모른다
        want = new.extra.get("want_order", [])
        return super().written(new, got) and want == [m for m, _ in got.extra["order"]][:len(want)]

    def _write_state(self, new: State) -> None:
        want = list(dict.fromkeys(new.active))
        with safeio.sqlite_tx(self.db()) as c:
            pid, _ = self._playset(c)
            dirs = dict(c.execute("select id, dirPath from mods"))
            unknown = [m for m in want if m not in dirs]
            if unknown:
                raise Vic3Error(f"런처 DB 에 없는 모드: {', '.join(unknown)}")
            seq = [m for m, _ in self._order(c, pid)]
            present = set(seq)
            seq = list(new.extra.get("want_order", seq))   # 순서 창에서 정한 전체 순서(꺼진 모드 포함)
            seq += [m for m in want if m not in present]
            # 켜질 자리(켜지는 모드들이 지금 있는 위치)에 want 를 그 순서대로 채운다. 꺼진 모드는 자리를 지킨다
            wanted = set(want)
            slots = [i for i, m in enumerate(seq) if m in wanted]
            for i, m in zip(slots, want):
                seq[i] = m
            for pos, m in enumerate(seq):
                if m in present:
                    c.execute("update playsets_mods set enabled=?, position=? where playsetId=? and modId=?",
                              (int(m in wanted), pos, pid, m))
                else:
                    c.execute("insert into playsets_mods(playsetId, modId, enabled, position) values (?, ?, 1, ?)",
                              (pid, m, pos))
        data = json.loads(self.content_load().read_text(encoding="utf-8-sig"))
        data["enabledMods"] = [{"path": dirs[m]} for m in want]
        # 런처가 쓰는 모양 그대로: 한 줄, 공백 없음, BOM·끝 줄바꿈 없음
        safeio.write_text_atomic(self.content_load(), json.dumps(data, ensure_ascii=False, separators=(",", ":")))
