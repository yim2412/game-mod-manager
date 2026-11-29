"""빅토리아 3: Paradox 런처 플레이셋(launcher-v2.sqlite) + 게임이 실제로 읽는 content_load.json (2026-11-29 실측).

- 사용자가 고른 것의 기준은 런처 DB 의 활성 플레이셋(playsets.isActive=1)이다. 런처는 '플레이'를 누를 때
  여기서 content_load.json 을 다시 만든다. 그래서 둘 다 쓴다. DB 를 먼저 쓰고 JSON 을 쓴다.
  JSON 에서 실패하면 write_state 가 상태 파일 둘 다를 백업으로 되돌린다(두 파일을 한 번에 원자적으로 쓸 수는 없다).
- 로드 순서가 뜻이 있다(뒤가 앞을 덮는다). 꺼져 있던 모드를 켜면 원래 자리에서 켠다 — 맨 뒤로 보내면 순서가 바뀐다.
- 식별자는 런처의 mods.id(UUID). 사람은 창작마당 번호로 고른다(find).
"""

from __future__ import annotations

import json
from pathlib import Path

from core import adapter, safeio
from core.adapter import Mod, State

CONTENT_LOAD = "content_load.json"
SOURCES = {"steam": "workshop", "local": "local"}


class Vic3Error(adapter.AdapterError):
    pass


class Victoria3Adapter(adapter.GameAdapter):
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
