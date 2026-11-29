"""이 PC 의 경로. 문서 폴더처럼 옮겨질 수 있는 곳은 Windows 에 물어본다."""

from __future__ import annotations

import ctypes
import os
import sys
import winreg
from pathlib import Path

from . import settings

def _repo_root() -> Path:
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parents[2]
    # 배포판은 exe 에 넣은 catalog.json(_MEIPASS)을 쓴다 — 받은 사람 PC 에는 저장소가 없다(2026-11-29 공개 결정).
    # 개발 중에 저장소의 catalog 를 다시 빌드 없이 쓰고 싶으면 GAMEMGR_REPO=<저장소> 를 준다
    repo = os.environ.get(settings.REPO_ENV)
    if repo and (Path(repo) / "catalog.json").exists():
        return Path(repo)
    return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))


REPO_ROOT = _repo_root()
CATALOG = REPO_ROOT / "catalog.json"
DEV_ROOT: Path | None = None  # 테스트·명령이 덮어쓸 때만. 평소에는 dev_root()


def dev_root() -> Path:
    """수정본(남의 모드 사본) 자리. 저장소는 공개라 그 안에 두지 않는다(2026-11-29 공개 결정).
    부를 때마다 정한다 — 불러올 때 굳히면 테스트가 임시 폴더를 정하기 전 값(진짜 %APPDATA%)이 남는다."""
    return DEV_ROOT or app_home() / "dev"
STATE = REPO_ROOT / "state"

STEAM_REG_KEY = r"Software\Valve\Steam"


def documents_dir() -> Path:
    # 이 PC 는 문서 폴더가 C:\Documents 로 옮겨져 있다. 환경변수로는 안 나온다.
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)  # CSIDL_PERSONAL
    return Path(buf.value)


def steam_path() -> Path | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STEAM_REG_KEY) as k:
            return Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return None


def app_home() -> Path:
    override = os.environ.get(settings.HOME_ENV)
    if override:
        return Path(override)
    return Path(os.environ["APPDATA"]) / settings.APP_NAME


def backups_root() -> Path:
    return app_home() / "backups"


def steam_libraries(steam: Path) -> list[Path]:
    """Steam 라이브러리 폴더들(첫째는 Steam 자신). 게임을 다른 드라이브에 깐 사람이 많다."""
    import vdf  # tools/ 가 경로에 있다(모든 입구가 넣는다)
    libs = [steam]
    f = steam / "steamapps" / "libraryfolders.vdf"
    if f.exists():
        data = vdf.load(f).get("libraryfolders", {})
        for v in data.values():
            if isinstance(v, dict) and v.get("path"):
                p = Path(v["path"])
                if p not in libs:
                    libs.append(p)
    return libs


def steam_library_of(appid: str, steam: Path | None = None) -> Path | None:
    """그 게임이 설치된 라이브러리. appmanifest 가 있는 곳. 모르면 None."""
    steam = steam if steam is not None else steam_path()
    if steam is None:
        return None
    try:
        libs = steam_libraries(steam)
    except (OSError, ValueError):
        return None  # libraryfolders.vdf 가 깨져도 다른 게임 정보까지 못 쓰게 되면 안 된다
    return next((lib for lib in libs if (lib / "steamapps" / f"appmanifest_{appid}.acf").exists()), None)


def placeholders(steam: Path | None = None) -> dict[str, str]:
    if steam is None:
        steam = steam_path()
    home = Path.home()
    return {
        "steam_common": str(steam / "steamapps" / "common") if steam else "",
        "documents": str(documents_dir()),
        "userprofile": str(home),
        "locallow": str(home / "AppData" / "LocalLow"),
        "localappdata": str(home / "AppData" / "Local"),
        "appdata": str(home / "AppData" / "Roaming"),
    }


def expand(template: str, ph: dict[str, str]) -> Path:
    return Path(template.format(**ph))
