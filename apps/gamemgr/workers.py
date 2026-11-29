"""읽기·쓰기를 화면 스레드 밖에서. 쓰기는 세이브까지 백업하느라 몇 초 걸릴 수 있다 — 그동안 창이 얼면 안 된다.

쓰기는 중간에 끊지 않는다(끊으면 백업만 있고 쓰기는 반쯤인 상태가 생길 수 있다). 창을 닫을 때는 끝날 때까지 기다린다.
"""

from __future__ import annotations

import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object, str)   # 예외, traceback 문자열


class Task(QRunnable):
    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args
        self.signals = _Signals()
        self.setAutoDelete(False)  # 신호가 다 전달되기 전에 지워지지 않게(Runner 가 들고 있다)

    def run(self):
        try:
            r = self.fn(*self.args)
        except BaseException as e:  # 작업 하나의 실패가 프로그램을 내리지 않게
            self.signals.failed.emit(e, traceback.format_exc())
            return
        self.signals.done.emit(r)


class Runner(QObject):
    """한 번에 하나만 돈다. 같은 게임 파일을 두 작업이 동시에 만지지 않게(잠금이 막지만 화면에서도 막는다)."""

    busy_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self._tasks: list[Task] = []

    def busy(self) -> bool:
        return bool(self._tasks)

    def submit(self, fn, *args, done=None, failed=None) -> Task:
        t = Task(fn, *args)
        if done:
            t.signals.done.connect(done)
        if failed:
            t.signals.failed.connect(failed)
        t.signals.done.connect(lambda _r, t=t: self._finish(t))
        t.signals.failed.connect(lambda _e, _tb, t=t: self._finish(t))
        self._tasks.append(t)
        self.busy_changed.emit(True)
        self.pool.start(t)
        return t

    def _finish(self, t: Task) -> None:
        if t in self._tasks:
            self._tasks.remove(t)
        if not self._tasks:
            self.busy_changed.emit(False)

    def wait(self, ms: int = -1) -> bool:
        return self.pool.waitForDone(ms)
