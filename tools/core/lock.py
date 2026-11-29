"""게임별 잠금: 프로그램과 명령이 같은 게임을 동시에 고치지 않게 한다.

%APPDATA%\\게임관리\\locks\\<slug>.lock 을 O_EXCL 로 만든다. 같은 스레드 안에서는 다시 들어갈 수 있다
(write_state 가 실패하면 그 안에서 restore 를 부르므로).
"""

from __future__ import annotations

import ctypes
import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import paths, settings


class Locked(RuntimeError):
    pass


_held: dict[str, list] = {}       # slug -> [스레드 id, 깊이]
_guard = threading.Lock()


def lock_path(slug: str) -> Path:
    return paths.app_home() / settings.LOCKS_DIR / f"{slug}.lock"


def pid_alive(pid: int) -> bool:
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ctypes.GetLastError() == 5  # 접근 거부면 살아 있는 것이다. 그 밖(87 등)은 없는 PID
    try:
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        return code.value == 259  # STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def _stale(p: Path) -> tuple[bool, str]:
    try:
        info = json.loads(p.read_text(encoding="utf-8"))
        pid = int(info["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        try:
            age = time.time() - p.stat().st_mtime
        except OSError:
            return True, "사라짐"
        # 막 만들고 아직 내용을 안 쓴 잠금일 수 있다
        return age > settings.LOCK_UNREADABLE_STALE_S, "내용을 읽을 수 없는 잠금"
    return not pid_alive(pid), f"PID {pid} 가 {info.get('at', '?')} 부터 쓰는 중"


def _acquire(slug: str) -> None:
    p = lock_path(slug)
    p.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):  # 남은 잠금을 한 번 치우고 다시 시도. 그 이상은 돌지 않는다
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            stale, who = _stale(p)
            if not stale:
                raise Locked(f"{slug} 은(는) 다른 곳에서 고치는 중이다({who}). 끝난 뒤 다시 하세요")
            try:
                p.unlink()
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "at": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
        return
    raise Locked(f"{slug} 잠금을 잡지 못했다: {p}")


@contextmanager
def game_lock(slug: str):
    me = threading.get_ident()
    with _guard:
        h = _held.get(slug)
        if h and h[0] != me:
            raise Locked(f"{slug} 은(는) 이 프로그램의 다른 작업이 고치는 중이다")
        if h:
            h[1] += 1
            nested = True
        else:
            nested = False
    if not nested:
        with _guard:
            _acquire(slug)
            _held[slug] = [me, 1]
    try:
        yield
    finally:
        with _guard:
            h = _held[slug]
            h[1] -= 1
            if h[1] == 0:
                del _held[slug]
                try:
                    lock_path(slug).unlink()
                except FileNotFoundError:
                    pass
