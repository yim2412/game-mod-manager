"""이 PC 의 경로. 문서 폴더처럼 옮겨질 수 있는 곳은 Windows 에 물어본다."""

from __future__ import annotations

import ctypes
import os
import winreg
from pathlib import Path

from . import settings

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG = REPO_ROOT / "catalog.json"
DEV_ROOT = REPO_ROOT / "dev"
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
