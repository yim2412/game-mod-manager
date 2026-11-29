"""반쯤 쓰인 파일을 남기지 않는 쓰기.

텍스트·일반 파일: 같은 폴더의 임시 파일에 다 쓰고 fsync 한 뒤 os.replace 로 바꿔 끼운다.
SQLite: 파일을 통째로 바꾸지 않는다. 런처가 열어 둔 DB 를 바꿔 끼우면 저널과 어긋난다.
트랜잭션(쓰기)과 백업 API(복사·되돌리기)로만 다룬다.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import settings

SQLITE_MAGIC = b"SQLite format 3\x00"


class SafeIOError(RuntimeError):
    pass


def _replace(tmp: str, path: Path) -> None:
    for i in range(settings.REPLACE_RETRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as e:
            if i == settings.REPLACE_RETRIES - 1:
                raise SafeIOError(f"다른 프로그램이 파일을 잡고 있어 바꾸지 못했다: {path} ({e})") from e
            time.sleep(settings.REPLACE_RETRY_WAIT_S)


def _atomic(path: Path, fill) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            fill(f)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_bytes_atomic(path: Path, data: bytes) -> None:
    _atomic(path, lambda f: f.write(data))


def write_text_atomic(path: Path, text: str, encoding: str = "utf-8") -> None:
    # 줄바꿈을 바꾸지 않는다. 게임이 쓴 \n / \r\n 을 그대로 둬야 diff 가 조용하다
    write_bytes_atomic(path, text.encode(encoding))


def copy_atomic(src: Path, dst: Path) -> None:
    """src 를 dst 로. 수정 시각도 옮긴다(게임 세이브 목록이 시각을 보여 준다)."""
    src, dst = Path(src), Path(dst)

    def fill(f):
        with open(src, "rb") as s:
            shutil.copyfileobj(s, f)

    _atomic(dst, fill)
    shutil.copystat(src, dst)


def is_sqlite(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(len(SQLITE_MAGIC)) == SQLITE_MAGIC
    except OSError:
        return False


def _ro_uri(p: Path) -> str:
    return Path(p).resolve().as_uri() + "?mode=ro"


def _need(p: Path) -> Path:
    p = Path(p)
    if not p.is_file():
        # sqlite3.connect 는 없는 파일을 빈 DB 로 새로 만든다. 경로 실수가 "빈 모드 목록"으로 보이게 된다
        raise SafeIOError(f"DB 파일이 없다: {p}")
    return p


@contextmanager
def sqlite_ro(path: Path):
    con = sqlite3.connect(_ro_uri(_need(path)), uri=True, timeout=settings.SQLITE_TIMEOUT_S)
    try:
        yield con
    finally:
        con.close()


@contextmanager
def sqlite_tx(path: Path):
    """BEGIN IMMEDIATE … COMMIT. 예외가 나면 ROLLBACK — 중간까지 쓴 것이 남지 않는다."""
    con = sqlite3.connect(_need(path), timeout=settings.SQLITE_TIMEOUT_S, isolation_level=None)
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
    finally:
        con.close()


def sqlite_snapshot(src: Path, dst: Path) -> None:
    """쓰는 중인 DB 도 일관된 한 시점으로 복사한다(copy2 는 쓰다 만 페이지를 담을 수 있다)."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    with sqlite_ro(src) as s:
        d = sqlite3.connect(dst)
        try:
            s.backup(d)
        finally:
            d.close()


def sqlite_restore(snapshot: Path, target: Path) -> None:
    """target 을 snapshot 내용으로. 파일을 바꿔 끼우지 않고 SQLite 잠금을 지나 쓴다."""
    target = _need(target)
    d = sqlite3.connect(target, timeout=settings.SQLITE_TIMEOUT_S, isolation_level=None)
    try:
        # 백업 API 는 상대가 잠그고 있으면 끝없이 다시 시도한다. 먼저 쓰기 잠금을 시간 제한으로 잡아 본다
        d.execute("BEGIN IMMEDIATE")
        d.execute("ROLLBACK")
        with sqlite_ro(snapshot) as s:
            s.backup(d)
    finally:
        d.close()
