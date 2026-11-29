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


class StaleState(RuntimeError):
    """읽은 뒤 누군가(대개 게임 안 모드 화면) 상태를 바꿨다. 그대로 쓰면 그 변경이 지워진다."""


class MissingStateFile(RuntimeError):
    pass


class WriteMismatch(RuntimeError):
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
        if got.active != new.active:
            self._rollback(b, targets)
            raise WriteMismatch(f"쓴 값과 다시 읽은 값이 달라 되돌렸습니다. 백업: {b}", b, restored=True)
        return b

    def _rollback(self, b: Path, targets: list[Path]) -> None:
        # 실행 여부는 방금 봤고 잠금을 쥐고 있다. 상태 파일만 되돌린다(세이브는 건드리지 않았다)
        backup.restore(b, yes=True, exe=[], only=targets)
