"""화면 없는 논리. 창(window.py)은 이것만 부른다 — 판단·쓰기·백업은 core·어댑터에 있고, 여기는 '고른 것'을 들고 있다.

체크박스를 바꿔도 파일은 안 바뀐다. apply() 를 불러야 write_state 를 지난다(expected = 불러올 때의 상태).
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import adapters  # noqa: E402
from core import adapter, backup, catalog, details, fork, journal, kinds, lock, paths, presets, running, safeio, share, steamugc  # noqa: E402
from core.adapter import Mod  # noqa: E402


@dataclass
class GameEntry:
    game: catalog.Game
    title: str
    supported: bool
    installed: bool


TITLES = {"civ6": "문명 6", "victoria3": "빅토리아 3", "rimworld": "림월드"}


NAME_CODE = re.compile(r"\[(?:END)?(?:COLOR|ICON)[^\]]*\]", re.I)


def shown_name(s: str) -> str:
    """이름에 섞인 문명 6 의 색·그림 기호를 뺀다(화면에 보일 때만. 저장·공유 코드는 원래 이름 그대로)."""
    return NAME_CODE.sub("", s).strip() or s


def move_ids(order: list[str], picked: set[str], target: int) -> list[str]:
    """고른 것을 (지금 순서대로) 모아 target 번째 줄 앞에 넣는다. target 은 옮기기 전 줄 번호, 맨 뒤는 len(order)."""
    return ([i for i in order[:target] if i not in picked] + [i for i in order if i in picked]
            + [i for i in order[target:] if i not in picked])


def moved_ids(before: list[str], after: list[str]) -> set[str]:
    """실제로 옮긴 모드. 하나를 맨 위로 올리면 나머지 번호가 다 밀리지만, 옮긴 것은 하나다(가장 긴 그대로인 줄을 뺀 나머지)."""
    at = {m: i for i, m in enumerate(before)}
    best: list[list[str]] = []                 # best[k] = after[k] 로 끝나는, 앞뒤가 그대로인 가장 긴 줄
    for k, m in enumerate(after):
        best.append(max((best[j] for j in range(k) if at[after[j]] < at[m]), key=len, default=[]) + [m])
    return set(after) - set(max(best, key=len, default=[]))


def scanned_names(path: Path | None = None) -> dict[str, str]:
    """스캔 결과(state/games.json)의 게임 이름. 없거나 망가져도 빈 것 — 이름이 없으면 slug 를 보여 줄 뿐이다."""
    p = path or (paths.STATE / "games.json")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return {str(g.get("appid")): g.get("name") for g in data.get("games", []) if g.get("appid") and g.get("name")}
    except (OSError, ValueError, AttributeError):
        return {}


def game_entries(cat: dict | None = None, names: dict[str, str] | None = None) -> list[GameEntry]:
    """지원하는 게임을 먼저, 나머지는 회색으로 보여 주려고 함께 돌려준다."""
    cat = cat if cat is not None else catalog.load()
    names = names if names is not None else scanned_names()
    out = []
    for appid in cat.get("games", {}):
        try:
            g = catalog.game(appid, cat)
        except (KeyError, ValueError):
            continue  # 항목 하나가 망가져도 목록 전체가 비면 안 된다
        sup = g.slug in adapters.REGISTRY
        inst = bool(g.config_files) and g.config_files[0].exists()
        # 이름: 한국어 표시 → catalog 의 name(배포판은 이것뿐) → 이 PC 스캔 결과 → slug
        out.append(GameEntry(g, TITLES.get(g.slug) or g.raw.get("name") or names.get(appid) or g.slug, sup, inst))
    return sorted(out, key=lambda e: (not e.supported, not e.installed, e.title.lower()))


def human_error(e: BaseException) -> str:
    """사람이 읽는 말. 코드별 문구는 여기 한 곳."""
    if isinstance(e, adapter.StaleState):
        return "불러온 뒤 게임(또는 런처) 안에서 모드 설정이 바뀌었습니다. 덮어쓰지 않았습니다. 다시 불러와서 골라 주세요."
    if isinstance(e, adapter.WriteMismatch):
        return f"쓴 결과를 다시 읽어 보니 달라서 원래대로 되돌렸습니다. 백업: {e.backup_dir}"
    if isinstance(e, sqlite3.OperationalError):
        return "설정 DB 를 다른 프로그램(게임·런처)이 쓰고 있어 기다리다 멈췄습니다. 그 프로그램을 끄고 다시 해 주세요."
    if isinstance(e, (share.ShareError, steamugc.SteamError, presets.PresetError)):
        return str(e)
    if isinstance(e, (running.GameRunning, lock.Locked, adapter.AdapterError, safeio.SafeIOError,
                      backup.BackupError, fork.ForkError, catalog.UnknownGame)):
        return str(e.args[0] if e.args else e)
    if isinstance(e, PermissionError):
        return f"파일에 접근할 수 없습니다(다른 프로그램이 잡고 있거나 권한이 없습니다): {e.filename or e}"
    return f"예상하지 못한 오류입니다: {type(e).__name__}: {e}"


class GameView:
    """한 게임의 모드 목록과, 사용자가 체크로 바꾼 것."""

    def __init__(self, game: catalog.Game):
        self.game = game
        self.ad = adapters.get(game)
        self.mods: list[Mod] = []
        self.state = None
        self.want: dict[str, bool | None] = {}
        self.has_order = False
        self.saved_order: list[str] = []                # 저장된 순서(꺼진 모드 포함, 순서 있는 게임만)
        self.order: list[str] = []                      # 순서 창에서 고른 것
        self.kinds: dict[str, kinds.Kind] = {}
        self.infos: dict[str, details.Info] = {}        # 써 넣은 한국어 설명
        self.updated: dict[str, int] = {}               # 창작마당 업데이트 시각
        self._details: dict[str, details.Detail] = {}   # 읽은 상세(불러올 때마다 비운다)

    def load(self) -> None:
        self.mods = self.ad.list_mods()
        self.state = self.ad.read_state()
        self.want = {m.id: m.extra.get("enabled") for m in self.mods}
        self.kinds = kinds.resolve(self.ad, self.mods)
        self.infos = details.load(self.game.slug)
        self.updated = details.workshop_updated(self.mods, self.game.appid)
        self._details = {}
        self.has_order = any(m.extra.get("position") is not None for m in self.mods)
        self.saved_order = [m.id for m in sorted((m for m in self.mods if m.extra.get("position") is not None),
                                                 key=lambda m: m.extra["position"])]
        self.order = list(self.saved_order)

    def original(self, mod_id: str) -> bool | None:
        return next(m.extra.get("enabled") for m in self.mods if m.id == mod_id)

    def set(self, mod_id: str, on: bool) -> None:
        if mod_id not in self.want:
            raise KeyError(mod_id)
        orig = self.original(mod_id)
        # 미정(None)을 끄는 것은 바꿀 것이 없다 — 미정으로 되돌려 둔다
        self.want[mod_id] = None if (orig is None and not on) else on

    # ---------- 순서 ----------
    def set_order(self, order: list[str]) -> None:
        if sorted(order) != sorted(self.saved_order):
            raise ValueError("순서에 빠지거나 겹치는 모드가 있다")
        self.order = list(order)

    def moved(self) -> list[Mod]:
        """순서를 옮긴 모드, 새 순서대로."""
        ids = moved_ids(self.saved_order, self.order)
        by = {m.id: m for m in self.mods}
        return [by[i] for i in self.order if i in ids]

    def in_order(self) -> list[Mod]:
        """화면에 보일 차례: 고른 순서대로, 순서가 없는 모드는 그 뒤에 원래대로."""
        at = {i: n for n, i in enumerate(self.order)}
        return sorted(self.mods, key=lambda m: at.get(m.id, len(at)))

    # ---------- 상세 ----------
    def cached_detail(self, mod_id: str):
        return self._details.get(mod_id)

    def detail(self, m: Mod):
        """모드 파일을 읽는다(처음엔 1초 넘게 걸리기도 한다 — 작업 스레드에서). 한 번 읽은 것은 다시 안 읽는다."""
        if m.id not in self._details:
            self._details[m.id] = self.ad.details(m)
        return self._details[m.id]

    def info_stale(self, mod_id: str) -> bool:
        i = self.infos.get(mod_id)
        return i is not None and details.is_stale(i, self.updated.get(mod_id))

    def need_names(self, d, names: dict[str, str]) -> list[str]:
        """필요한 모드의 이름. 이 PC 에 있으면 목록에 보이는 이름과 켜짐 여부까지."""
        by = {m.id.lower(): m for m in self.mods}
        out = []
        for i, title in d.needs:
            m = by.get(i.lower())
            if m is None:
                out.append(f"{title} (이 PC의 목록에서 찾지 못함)")
            else:
                out.append(f"{names.get(m.id) or m.title or title}" + ("" if self.want.get(m.id) else " (꺼져 있음)"))
        return out

    # ---------- 종류 ----------
    def kind_counts(self) -> list[tuple[str, int]]:
        return kinds.counts(self.ad, self.kinds)

    def set_kind(self, ids: list[str], name: str | None) -> int:
        """종류를 직접 정한다(None 이면 자동으로 되돌린다). 게임 설정과 상관없어 바로 저장한다. 체크해 둔 것은 그대로다."""
        n = kinds.set_kinds(self.ad, {i: name for i in ids})
        self.kinds = kinds.resolve(self.ad, self.mods)
        return n

    def set_many(self, ids: list[str], on: bool) -> int:
        """여러 모드를 한꺼번에 체크하거나 푼다. 끌 수 없는 모드(림월드 본편)는 건너뛴다. 바뀐 수를 돌려준다."""
        n = 0
        for i in ids:
            if not on and i in self.ad.ALWAYS_ON:
                continue
            before = self.want[i]
            self.set(i, on)
            n += self.want[i] != before
        return n

    def discard(self) -> None:
        self.order = list(self.saved_order)
        self.want = {m.id: m.extra.get("enabled") for m in self.mods}

    def pending(self) -> tuple[list[Mod], list[Mod]]:
        on = [m for m in self.mods if self.want[m.id] is True and m.extra.get("enabled") is not True]
        off = [m for m in self.mods if self.want[m.id] is False and m.extra.get("enabled") is True]
        return on, off

    def dirty(self) -> bool:
        on, off = self.pending()
        return bool(on or off or self.order != self.saved_order)

    def new_state(self):
        on, off = self.pending()
        new = self.ad.with_changes(self.state, [m.id for m in on], [m.id for m in off])
        return self.ad.with_order(new, self.order) if self.order != self.saved_order else new

    def warnings(self, p: share.Plan | None = None) -> list[tuple[Mod, str]]:
        """적용하면 새로 생길 주의(체크한 것, 또는 공유 코드 계획 p). 막지는 않고 적용 전에 보여 준다."""
        new = self.new_state() if p is None else share.new_state(self.ad, self.state, p)
        return self.ad.new_notes(self.mods, self.state, new)

    def reason(self) -> str:
        on, off = self.pending()
        parts = []
        if on:
            parts.append("켜기: " + ", ".join(m.title or m.id for m in on))
        if off:
            parts.append("끄기: " + ", ".join(m.title or m.id for m in off))
        moved = self.moved()
        if moved:
            parts.append("순서: " + ", ".join(m.title or m.id for m in moved))
        return "프로그램 · " + " / ".join(parts)

    def apply(self) -> Path:
        """파일을 쓰는 유일한 길. 끝나면 다시 불러온다(쓴 결과를 화면이 그대로 보여 주게)."""
        if not self.dirty():
            raise adapter.AdapterError("바꿀 것이 없습니다.")
        b = self.ad.write_state(self.new_state(), self.reason(), expected=self.state)
        self.load()
        return b

    def running(self) -> list[str]:
        return self.ad.running()

    # ---------- 공유 코드 ----------
    def share_code(self) -> str:
        """저장된 상태(체크만 하고 적용 안 한 것은 빼고)를 코드로."""
        return share.encode(self.game.slug, self.mods)

    def share_plan(self, text: str) -> share.Plan:
        return share.plan(share.decode(text), self.game.slug, self.mods)

    def apply_share(self, p: share.Plan) -> Path:
        """코드대로 쓴다. write_state 를 지난다(expected = 불러올 때의 상태). 끝나면 다시 불러온다."""
        if not p.changes():
            raise adapter.AdapterError("바꿀 것이 없습니다.")
        b = share.apply(self.ad, self.state, p)
        self.load()
        return b


def backups_of(slug: str) -> list[dict]:
    out = []
    for d in backup.list_backups(slug):
        try:
            m = backup.read_manifest(d)
        except (OSError, ValueError) as e:
            out.append({"dir": d, "created": "?", "reason": f"(manifest 를 못 읽음: {e})", "keep": False, "files": 0})
            continue
        out.append({"dir": d, "created": m.get("created", "?"), "reason": m.get("reason", ""), "keep": m.get("keep", False),
                    "files": sum(len(i.get("files", [])) for i in m.get("items", []))})
    return out


def recent_log(slug: str | None, n: int = 200) -> list[dict]:
    return journal.recent(slug, n)
