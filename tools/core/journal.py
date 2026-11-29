"""작업 기록: 무엇을 언제 왜 바꿨는지 %APPDATA%\\게임관리\\log.jsonl 에 한 줄씩.

기록은 core 함수 안에서 남긴다. 명령으로 하든 프로그램으로 하든 빠지지 않게 하려는 것이다.
기록을 못 남겨도 이미 끝난 작업을 되돌리지 않는다(경고만).
"""

from __future__ import annotations

import json
import os
import time
import warnings
from pathlib import Path

from . import paths, settings


def journal_path() -> Path:
    return paths.app_home() / settings.JOURNAL_FILE


def record(action: str, slug: str, ok: bool = True, **fields) -> None:
    entry = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "ts": time.time(), "action": action, "slug": slug,
             "ok": ok, "pid": os.getpid(), **fields}
    line = json.dumps(entry, ensure_ascii=False, default=str) + "\n"
    p = journal_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError as e:
        warnings.warn(f"작업 기록을 남기지 못했다({e}): {line.strip()}")


def recent(slug: str | None = None, n: int = 50) -> list[dict]:
    """최신이 먼저. 깨진 줄은 건너뛴다(쓰다 끊긴 마지막 줄 하나 때문에 기록 전체를 못 읽으면 안 된다)."""
    p = journal_path()
    if not p.exists():
        return []
    out = []
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and (slug is None or e.get("slug") == slug):
                out.append(e)
    return out[::-1][:n]
