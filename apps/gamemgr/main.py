"""게임관리 프로그램 시작점.

    .venv\\Scripts\\python.exe apps\\gamemgr\\main.py      (개발)
    dist\\게임관리\\게임관리.exe                           (빌드: build.ps1)
"""

from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import model  # noqa: E402  (tools 경로를 잡는다)
from core import paths  # noqa: E402

CRASH_LOG = "crash.log"


def crash_log_path() -> Path:
    return paths.app_home() / CRASH_LOG


def write_crash(exc_type, exc, tb) -> Path:
    p = crash_log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        f.write("".join(traceback.format_exception(exc_type, exc, tb)))
    return p


def smoke(out: Path, timeout_s: float = 30) -> int:
    """빌드한 exe 가 실제로 뜨는지: 창을 만들고 첫 게임 목록을 읽어 결과를 파일에 쓴다(콘솔 없는 exe 라 print 가 안 보인다).
    읽기만 한다 — 아무것도 적용하지 않는다."""
    from PySide6.QtWidgets import QApplication

    from window import MainWindow

    app = QApplication([])
    errors = []
    w = MainWindow()
    w._show_error = lambda title, e, tb: errors.append(f"{title}: {model.human_error(e)}\n{tb}")
    end = time.monotonic() + timeout_s
    while time.monotonic() < end and w.view is None and not errors:
        app.processEvents()
        time.sleep(0.05)
    w.runner.wait()
    ok = w.view is not None and not errors
    lines = [f"[{'OK' if ok else 'FAIL'}] frozen={getattr(sys, 'frozen', False)} catalog={paths.CATALOG}",
             f"games={w.games.count()} title={w.title.text()} rows={w.table.rowCount()}"] + errors
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if ok else 1


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 2 and args[0] == "--smoke":
        return smoke(Path(args[1]))
    from core import steamugc
    if args and args[0] == steamugc.WORKER_FLAG:
        # 창작마당 자동 구독 worker(배포판은 같은 exe 를 이 표시로 다시 띄운다). 화면을 띄우지 않는다
        return steamugc.worker_main(args[1:])

    from PySide6.QtWidgets import QApplication, QMessageBox

    from window import MainWindow

    app = QApplication(sys.argv[:1] + args)
    app.setApplicationName("게임관리")
    import theme
    theme.apply(app)

    def hook(t, e, tb):
        # 창이 말없이 사라지면 원인을 볼 화면조차 없다(피파·국방에서 겪음). 기록하고 보여 준다
        try:
            p = write_crash(t, e, tb)
            QMessageBox.critical(None, "오류", f"{model.human_error(e)}\n\n자세한 내용: {p}")
        except Exception:
            traceback.print_exception(t, e, tb)

    sys.excepthook = hook
    w = MainWindow()
    w.show()
    w.show_first_notice()
    w.start_update_check()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
