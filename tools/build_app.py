"""프로그램을 exe 로 빌드하고, 만든 exe 를 실제로 띄워 확인하고, 바탕화면 바로가기를 만든다.

    .venv\\Scripts\\python.exe tools\\build_app.py              빌드 + exe 스모크 + 바로가기
    .venv\\Scripts\\python.exe tools\\build_app.py --no-shortcut

결과는 [OK]/[FAIL] 로 찍는다. 빌드는 1~2분 걸리고, PyInstaller 는 분석 구간에서 한참 멈춘 것처럼 보이는 게 정상이다.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "게임관리.spec"
DIST = ROOT / "dist" / "게임관리"
EXE = DIST / "게임관리.exe"
SHORTCUT_NAME = "게임관리.lnk"
SMOKE_TIMEOUT_S = 90


def desktop_dir() -> Path:
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY (옮겨져 있을 수 있다)
    return Path(buf.value)


def build() -> bool:
    if ".venv" not in Path(sys.executable).parts:
        # 시스템 파이썬에는 PyQt6 가 같이 깔려 있어 섞일 수 있다
        print(f"[FAIL] .venv 의 파이썬으로 실행하세요: .venv\\Scripts\\python.exe tools\\build_app.py  (지금: {sys.executable})")
        return False
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(SPEC)], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    took = time.monotonic() - t
    if r.returncode != 0 or not EXE.exists():
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        print(f"[FAIL] 빌드 실패 (rc={r.returncode}, {took:.0f}초)")
        return False
    bad = [p.name for p in (DIST / "_internal").iterdir() if p.name.lower().startswith("pyqt")]
    if bad:
        print(f"[FAIL] PyQt 가 섞여 들어갔다: {bad}")
        return False
    print(f"[OK] 빌드 {EXE} ({took:.0f}초)")
    return True


def smoke() -> bool:
    out = Path(tempfile.gettempdir()) / f"gamemgr_smoke_{os.getpid()}.txt"
    out.unlink(missing_ok=True)
    # 받은 사람 PC 처럼: 저장소 catalog 를 가리키는 개발용 변수를 빼고, exe 안의 사본을 읽는지 본다
    env = {k: v for k, v in os.environ.items() if k != "GAMEMGR_REPO"} | {"QT_QPA_PLATFORM": "offscreen"}
    try:
        r = subprocess.run([str(EXE), "--smoke", str(out)], env=env, timeout=SMOKE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/F", "/T", "/IM", EXE.name], capture_output=True)
        print(f"[FAIL] exe 스모크가 {SMOKE_TIMEOUT_S}초 안에 끝나지 않았다")
        return False
    text = out.read_text(encoding="utf-8") if out.exists() else "(결과 파일 없음 — exe 가 시작하다 죽었다. %APPDATA%\\게임관리\\crash.log 확인)"
    out.unlink(missing_ok=True)
    print(text.rstrip())
    bundled = str(DIST / "_internal" / "catalog.json") in text
    if not bundled:
        print("[FAIL] exe 가 자기 안의 catalog.json 을 읽지 않았다(배포판은 저장소가 없다)")
    ok = r.returncode == 0 and text.startswith("[OK]") and bundled
    print(f"[{'OK' if ok else 'FAIL'}] exe 스모크 (rc={r.returncode})")
    return ok


def shortcut() -> bool:
    lnk = desktop_dir() / SHORTCUT_NAME
    # 한글 경로를 명령 문자열에 넣으면 PowerShell 이 코드페이지에 따라 깨뜨린다 → 환경변수로 넘긴다
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:GM_LNK);"
          "$s.TargetPath=$env:GM_EXE;$s.WorkingDirectory=$env:GM_DIR;$s.IconLocation=$env:GM_EXE+',0';"
          "$s.Description='게임 모드 켜기·끄기';$s.Save()")
    env = {**os.environ, "GM_LNK": str(lnk), "GM_EXE": str(EXE), "GM_DIR": str(DIST)}
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                       capture_output=True, text=True, encoding="oem", errors="replace")
    ok = r.returncode == 0 and lnk.exists()
    print(f"[{'OK' if ok else 'FAIL'}] 바탕화면 바로가기 {lnk}" + ("" if ok else f"\n{r.stderr}"))
    return ok


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not build() or not smoke():
        return 1
    if "--no-shortcut" not in args and not shortcut():
        return 1
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="replace")
    sys.exit(main())
