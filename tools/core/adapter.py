"""게임 어댑터의 기본 틀.

쓰기 순서(실행 중 거부 → 백업 → 쓰기 → 다시 읽어 확인)는 여기 write_state() 에 고정한다.
어댑터는 _write_state() 만 채우므로 백업을 빼먹는 어댑터가 생길 수 없다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import backup, catalog, running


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
    extra: dict = field(default_factory=dict)   # 게임별로 보존해야 하는 값(버전·DLC 목록 등)


class GameRunning(RuntimeError):
    pass


class WriteMismatch(RuntimeError):
    def __init__(self, msg: str, backup_dir: Path):
        super().__init__(msg)
        self.backup_dir = backup_dir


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
    def write_state(self, new: State, reason: str) -> Path:
        on = self.running()
        if on:
            raise GameRunning(f"{self.slug} 실행 중({', '.join(on)}) — 종료 후 다시 하세요. 켜진 채로 쓰면 게임이 덮어씁니다.")
        b = backup.create(self.slug, self.config_files() + self.save_dirs(), reason)
        self._write_state(new)
        got = self.read_state()
        if got.active != new.active:
            raise WriteMismatch(f"쓴 값과 다시 읽은 값이 다릅니다. 백업: {b}", b)
        return b
