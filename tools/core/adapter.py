"""게임 어댑터의 기본 틀.

쓰기 순서는 write_state() 에 고정한다. 어댑터는 _write_state() 만 채우므로 이 순서를 빠뜨리는 어댑터가 생길 수 없다.
  잠금 → 실행 중 거부 → 그사이 바뀌었는지 → 상태 파일이 있는지 → 백업 → 쓰기 → 다시 읽어 확인
  → (쓰기가 죽었거나 값이 다르면) 상태 파일만 백업으로 되돌림 → 기록
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import backup, catalog, journal, lock, running

GameRunning = running.GameRunning  # 예전 이름으로 잡던 곳을 위해


OTHER = "기타"                # 종류를 못 정한 모드. 모든 어댑터의 KINDS 에 있다


@dataclass
class Mod:
    id: str                     # 게임이 상태 파일에 쓰는 식별자 (RimWorld packageId 등)
    title: str | None
    source: str                 # "workshop" | "local" | "dev"
    path: Path
    workshop_id: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class State:
    active: list[str]           # 켜진 모드, 로드 순서대로
    extra: dict = field(default_factory=dict)   # 게임별로 보존해야 하는 값. 모드와 상관없이 바뀌는 값은 넣지 않는다(StaleState 오탐)


class AdapterError(RuntimeError):
    """어댑터 쪽 실패의 공통 부모. 입구(gm.py·프로그램)는 이것 하나로 잡아 사람 말로 보여 준다."""


class StaleState(AdapterError):
    """읽은 뒤 누군가(대개 게임 안 모드 화면) 상태를 바꿨다. 그대로 쓰면 그 변경이 지워진다."""


class MissingStateFile(AdapterError):
    pass


class WriteMismatch(AdapterError):
    def __init__(self, msg: str, backup_dir: Path, restored: bool):
        super().__init__(msg)
        self.backup_dir = backup_dir
        self.restored = restored


def _unique(ps: list[Path]) -> list[Path]:
    seen, out = set(), []
    for p in ps:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            out.append(Path(p))
    return out


class GameAdapter:
    KINDS: tuple[str, ...] = (OTHER,)          # 이 게임의 모드 종류, 보여 줄 차례대로
    ALWAYS_ON: frozenset[str] = frozenset()    # 끌 수 없는 모드. 한꺼번에 끌 때 건너뛴다
    REORDER = False                            # 사용자가 순서를 직접 바꿀 수 있는 게임(with_order 를 채운 것)

    def __init__(self, game: catalog.Game):
        self.game = game

    @property
    def slug(self) -> str:
        return self.game.slug

    # --- 어댑터가 채울 것 ---
    def list_mods(self) -> list[Mod]:
        raise NotImplementedError

    def read_state(self) -> State:
        raise NotImplementedError

    def state_files(self) -> list[Path]:
        """_write_state 가 실제로 고치는 파일. 하나라도 없으면 쓰지 않는다(경로 오타가 조용히 지나가지 않게)."""
        raise NotImplementedError

    def _write_state(self, new: State) -> None:
        raise NotImplementedError

    def normalize(self, s: State) -> State:
        """비교 전에 맞출 모양. 로드 순서가 없는 게임(문명 6)은 정렬한다. 기본은 그대로(순서가 뜻이 있다)."""
        return s

    def auto_kind(self, m: Mod) -> str | None:
        """모드 파일을 읽어 정한 대표 종류(KINDS 중 하나). 모르면 None. 읽기만 한다."""
        return None

    def details(self, m: Mod):
        """모드 파일을 읽어 만든 상세(core.details.Detail). 읽기만 한다. 안 만든 게임은 빈 것."""
        from .details import Detail
        return Detail()

    def notes(self, mods: list[Mod], s: State) -> dict[str, list[str]]:
        """상태가 s 일 때 모드마다 띄울 주의. 저장하기 전의 상태로도 부른다."""
        return {}

    # --- 공통 도우미 ---
    def new_notes(self, mods: list[Mod], cur: State, new: State) -> list[tuple[Mod, str]]:
        """cur 를 new 로 바꾸면 켜진 모드에 새로 생길 주의. 이미 켜져 있던 모드에 원래 있던 것은 뺀다."""
        before, after = self.notes(mods, cur), self.notes(mods, new)
        was, on = set(cur.active), set(new.active)
        return [(m, n) for m in mods if m.id in on for n in after.get(m.id, [])
                if m.id not in was or n not in before.get(m.id, [])]

    def find(self, token: str, mods: list[Mod] | None = None) -> list[Mod]:
        """사람이 친 이름표(게임 식별자 또는 창작마당 번호)에 맞는 모드. 창작마당 항목 하나에 모드가 여럿일 수 있다."""
        t = token.strip().lower()
        return [m for m in (self.list_mods() if mods is None else mods)
                if m.id.lower() == t or (m.workshop_id is not None and m.workshop_id == t)]

    def with_changes(self, cur: State, enable: list[str] = (), disable: list[str] = ()) -> State:
        """켜는 것은 끝에 붙이고(순서 있는 게임) 끄는 것은 뺀다. extra 는 그대로 둔다."""
        off = set(disable)
        active = [i for i in cur.active if i not in off]
        active += [i for i in dict.fromkeys(enable) if i not in active and i not in off]
        return self.normalize(State(active, dict(cur.extra)))

    def with_order(self, s: State, order: list[str]) -> State:
        """s 에서 순서만 order(꺼진 모드까지 전부)로 바꾼 상태. REORDER 인 게임만 채운다."""
        raise AdapterError(f"{self.slug} 는 순서 바꾸기를 지원하지 않습니다.")

    def written(self, new: State, got: State) -> bool:
        """쓴 뒤 다시 읽은 got 이 쓰려던 new 와 같은가. 켜진 모드 말고도 쓰는 게 있으면 어댑터가 더 본다."""
        return got.active == new.active

    # --- 기본값은 catalog.json 에서 ---
    def config_files(self) -> list[Path]:
        return list(self.game.config_files)

    def save_dirs(self) -> list[Path]:
        return list(self.game.save_dirs)

    def running(self) -> list[str]:
        return running.is_running(self.game.exe)

    # --- 고정된 순서 ---
    def write_state(self, new: State, reason: str, *, expected: State) -> Path:
        """expected: 화면에 보여 주고 바꾸기 시작한 그 상태. 지금 상태가 이것과 다르면 쓰지 않는다."""
        new = self.normalize(new)
        with lock.game_lock(self.slug):
            try:
                b = self._write_locked(new, reason, expected)
            except Exception as e:
                journal.record("write_state", self.slug, ok=False, reason=reason, error=str(e),
                               error_type=type(e).__name__, want=new.active)
                raise
        journal.record("write_state", self.slug, reason=reason, before=expected.active, after=new.active, backup=b)
        return b

    def _write_locked(self, new: State, reason: str, expected: State) -> Path:
        on = self.running()
        if on:
            raise GameRunning(f"{self.slug} 실행 중({', '.join(on)}) — 종료 후 다시 하세요. 켜진 채로 쓰면 게임이 덮어씁니다.")
        cur = self.read_state()
        if cur != expected:
            raise StaleState(f"{self.slug} 상태가 읽은 뒤 바뀌었습니다(게임 안에서 바꾸셨나요?). 다시 읽고 하세요.")
        targets = self.state_files()
        missing = [str(p) for p in targets if not Path(p).exists()]
        if missing:
            raise MissingStateFile(f"{self.slug} 상태 파일이 없어 쓰지 않습니다: {', '.join(missing)}")
        b = backup.create(self.slug, _unique(targets + self.config_files() + self.save_dirs()), reason)
        try:
            self._write_state(new)
            got = self.read_state()
        except BaseException:
            self._rollback(b, targets)
            raise
        if not self.written(new, got):
            self._rollback(b, targets)
            raise WriteMismatch(f"쓴 값과 다시 읽은 값이 달라 되돌렸습니다. 백업: {b}", b, restored=True)
        return b

    def _rollback(self, b: Path, targets: list[Path]) -> None:
        # 실행 여부는 방금 봤고 잠금을 쥐고 있다. 상태 파일만 되돌린다(세이브는 건드리지 않았다)
        backup.restore(b, yes=True, exe=[], only=targets)
