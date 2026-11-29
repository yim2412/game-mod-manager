"""게임이 켜져 있는지. 켜진 채로 설정을 쓰면 게임이 종료하면서 덮어쓴다."""

from __future__ import annotations

import csv
import io
import subprocess

from . import settings


def running_exes() -> set[str]:
    # tasklist 는 OEM 코드페이지로 출력한다(이 PC 65001, 보통 PC 949). 이름은 대개 ASCII 지만 명시한다.
    # CREATE_NO_WINDOW: 창 없는 exe 에서 부르면 Windows 가 tasklist 용 콘솔 창을 잠깐 띄운다 — 클릭마다 깜빡였다(2026-11-29 사용자)
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                         encoding="oem", errors="replace", timeout=settings.TASKLIST_TIMEOUT_S, check=True,
                         creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return {row[0].lower() for row in csv.reader(io.StringIO(out)) if row}


def is_running(exe_names: list[str], current: set[str] | None = None) -> list[str]:
    """켜져 있는 것의 이름 목록. 비어 있으면 안 켜져 있다."""
    if not exe_names:
        return []
    cur = running_exes() if current is None else current
    return [n for n in exe_names if n.lower() in cur]


class GameRunning(RuntimeError):
    pass


def ensure_stopped(slug: str, exe_names: list[str], current: set[str] | None = None) -> None:
    on = is_running(exe_names, current)
    if on:
        raise GameRunning(f"{slug} 실행 중({', '.join(on)}) — 종료 후 다시 하세요. 켜진 채로 쓰면 게임이 덮어씁니다.")
