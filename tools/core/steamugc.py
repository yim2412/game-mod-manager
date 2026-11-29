"""창작마당 자동 구독(2026-11-29 사용자 결정: 공유 코드에 있는데 없는 모드는 프로그램이 구독해 받는다).

방식: 게임에 이미 깔린 steam_api64.dll 을 빌려, 따로 띄운 작은 프로세스(worker)에서 그 게임 번호(SteamAppId)로 Steam 에 붙어
ISteamUGC::SubscribeItem 을 부르고, 받기가 끝날 때까지 상태를 읽는다.
- dll 을 프로그램에 넣어 배포하지 않는다(Steamworks 재배포 조건). 깔린 게임 것을 쓴다.
- dll 은 "SteamAPI_SteamUGC_v<NNN>" 입구가 있는 것만 쓴다. 옛 dll(이 PC 문명 6, 2025-01)은 이 입구가 없고, 옛 입구는
  인터페이스 판 문자열을 dll 과 정확히 맞춰야 한다 — 틀리면 엉뚱한 함수를 부른다. 그래서 그 게임 폴더에 없으면
  같은 PC 의 다른 게임 dll 을 쓴다. 어느 dll 이든 Steam 에 내미는 번호는 대상 게임 것이라 구독은 그 게임으로 들어간다.
- 따로 프로세스로 띄우는 이유: 붙어 있는 동안 Steam 에 "그 게임 하는 중" 으로 보이는데 프로세스가 끝나면 바로 풀린다.
  dll 이 죽어도 프로그램은 산다.
- 쓸 dll 이 없거나 Steam 이 꺼져 있으면 사람 말로 실패를 돌려주고, 화면은 창작마당 페이지를 여는 것으로 대신한다.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import paths, settings

ACCESSOR_RE = re.compile(rb"SteamAPI_SteamUGC_v(\d{3})")
SUBSCRIBED, LEGACY, INSTALLED, NEEDS_UPDATE, DOWNLOADING, DOWNLOAD_PENDING = 1, 2, 4, 8, 16, 32
BUSY = NEEDS_UPDATE | DOWNLOADING | DOWNLOAD_PENDING
DONE, FAILED, TIMEOUT, STALLED = "installed", "failed", "timeout", "stalled"
WORKER_FLAG = "--steam-worker"


class SteamError(RuntimeError):
    pass


# ---------- dll 고르기 ----------

def accessor_name(dll: Path) -> str | None:
    """dll 이 가진 가장 새 'SteamAPI_SteamUGC_vNNN' 입구 이름. 없으면 None(옛 dll)."""
    try:
        found = ACCESSOR_RE.findall(Path(dll).read_bytes())
    except OSError:
        return None
    return f"SteamAPI_SteamUGC_v{max(found).decode()}" if found else None


def _dlls_under(folder: Path, depth: int) -> list[Path]:
    out = []
    base = len(folder.parts)
    for root, dirs, files in os.walk(folder):
        if len(Path(root).parts) - base >= depth:
            dirs[:] = []
        if "steam_api64.dll" in (f.lower() for f in files):
            out.append(Path(root) / next(f for f in files if f.lower() == "steam_api64.dll"))
    return sorted(out)


def _install_dir(lib: Path, appid: str) -> Path | None:
    import vdf
    acf = lib / "steamapps" / f"appmanifest_{appid}.acf"
    try:
        d = vdf.load(acf).get("AppState", {}).get("installdir")
    except (OSError, ValueError):
        return None
    return lib / "steamapps" / "common" / d if d else None


def find_dll(appid: str, steam: Path | None = None) -> Path | None:
    """쓸 수 있는 steam_api64.dll: 그 게임 폴더 → 같은 PC 의 다른 게임 폴더. 입구가 있는 것만."""
    steam = steam if steam is not None else paths.steam_path()
    if steam is None:
        return None
    try:
        libs = paths.steam_libraries(steam)
    except (OSError, ValueError):
        libs = [steam]
    own = [d for lib in libs for d in [_install_dir(lib, appid)] if d and d.is_dir()]
    others = [g for lib in libs for g in sorted((lib / "steamapps" / "common").glob("*"))
              if g.is_dir() and g not in own]
    for folder in own + others:
        for dll in _dlls_under(folder, settings.STEAM_DLL_DEPTH):
            if accessor_name(dll):
                return dll
    return None


# ---------- Steam 부르기(ctypes) ----------

class SteamApi:
    """steam_api64.dll 의 평면 API 중 구독에 쓰는 것만."""

    def __init__(self, dll: Path, appid: str, loader=ctypes.CDLL):
        os.environ["SteamAppId"] = str(appid)     # dll 을 올리기 전에. Steam 은 이 번호의 게임으로 본다
        os.environ["SteamGameId"] = str(appid)
        name = accessor_name(dll)
        if not name:
            raise SteamError("이 steam_api64.dll 은 너무 옛날 판이라 쓸 수 없습니다.")
        self.lib = lib = loader(str(dll))
        if hasattr(lib, "SteamAPI_InitFlat"):
            msg = ctypes.create_string_buffer(1024)
            lib.SteamAPI_InitFlat.restype = ctypes.c_int
            if lib.SteamAPI_InitFlat(msg) != 0:
                raise SteamError(_init_error(msg.value.decode("utf-8", "replace")))
        else:
            lib.SteamAPI_Init.restype = ctypes.c_bool
            if not lib.SteamAPI_Init():
                raise SteamError(_init_error(""))
        acc = getattr(lib, name)
        acc.restype = ctypes.c_void_p
        self.ugc = acc()
        if not self.ugc:
            lib.SteamAPI_Shutdown()
            raise SteamError("Steam 창작마당 기능을 열지 못했습니다.")
        u64, vp = ctypes.c_uint64, ctypes.c_void_p
        self._sub = lib.SteamAPI_ISteamUGC_SubscribeItem
        self._sub.argtypes, self._sub.restype = [vp, u64], u64
        self._dl = lib.SteamAPI_ISteamUGC_DownloadItem
        self._dl.argtypes, self._dl.restype = [vp, u64, ctypes.c_bool], ctypes.c_bool
        self._state = lib.SteamAPI_ISteamUGC_GetItemState
        self._state.argtypes, self._state.restype = [vp, u64], ctypes.c_uint32
        self._info = lib.SteamAPI_ISteamUGC_GetItemDownloadInfo
        self._info.argtypes = [vp, u64, ctypes.POINTER(u64), ctypes.POINTER(u64)]
        self._info.restype = ctypes.c_bool

    def subscribe(self, wid: int) -> None:
        self._sub(self.ugc, wid)
        self._dl(self.ugc, wid, True)            # 받기를 앞으로 당긴다

    def state(self, wid: int) -> tuple[int, int, int]:
        got, total = ctypes.c_uint64(0), ctypes.c_uint64(0)
        self._info(self.ugc, wid, ctypes.byref(got), ctypes.byref(total))
        return int(self._state(self.ugc, wid)), got.value, total.value

    def pump(self) -> None:
        self.lib.SteamAPI_RunCallbacks()

    def close(self) -> None:
        self.lib.SteamAPI_Shutdown()


def _init_error(detail: str) -> str:
    base = "Steam 에 연결하지 못했습니다. Steam 이 켜져 있는지, 이 게임을 가진 계정으로 로그인했는지 확인해 주세요."
    return f"{base} ({detail})" if detail else base


# ---------- 기다리기(화면·Steam 없이 테스트하는 논리) ----------

def wait_items(api, ids: list[int], emit=None, *, timeout: float | None = None, stall: float | None = None,
               poll: float | None = None, clock=time.monotonic, sleep=time.sleep) -> dict[str, str]:
    """구독을 걸고 전부 받을 때까지 기다린다. {번호: installed|stalled|timeout}.

    stall: 받은 양(또는 상태)이 이만큼 그대로면 그 모드는 멈춘 것으로 본다 — Steam 이 받기를 시작조차 안 하는 경우가 있다.
    """
    timeout = settings.STEAM_SUBSCRIBE_TIMEOUT_S if timeout is None else timeout
    stall = settings.STEAM_STALL_S if stall is None else stall
    poll = settings.STEAM_POLL_S if poll is None else poll
    emit = emit or (lambda ev: None)
    start = clock()
    for w in ids:
        api.subscribe(w)
        emit({"id": str(w), "event": "subscribed"})
    left = {w: (None, start) for w in ids}           # 번호 → (마지막으로 본 상태, 바뀐 시각)
    out: dict[str, str] = {}
    while left:
        api.pump()
        now = clock()
        for w in list(left):
            flags, got, total = api.state(w)
            seen = (flags, got, total)
            last, since = left[w]
            if flags & SUBSCRIBED and flags & INSTALLED and not flags & BUSY:
                out[str(w)] = DONE
                del left[w]
                emit({"id": str(w), "event": DONE, "got": got, "total": total})
                continue
            if seen != last:
                left[w] = (seen, now)
                emit({"id": str(w), "event": "progress", "flags": flags, "got": got, "total": total})
            elif now - since >= stall:
                out[str(w)] = STALLED
                del left[w]
                emit({"id": str(w), "event": STALLED})
        if left and now - start >= timeout:
            for w in left:
                out[str(w)] = TIMEOUT
                emit({"id": str(w), "event": TIMEOUT})
            break
        if left:
            sleep(poll)
    return out


# ---------- 따로 띄운 프로세스 ----------

def worker_main(argv: list[str]) -> int:
    """worker: <appid> <dll> <번호...> → 한 줄에 JSON 하나씩. 마지막 줄은 {"result": {...}} 또는 {"error": "..."}."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    def emit(ev):
        print(json.dumps(ev, ensure_ascii=False), flush=True)

    try:
        appid, dll, ids = argv[0], Path(argv[1]), [int(x) for x in argv[2:]]
    except (IndexError, ValueError):
        emit({"error": "worker 인자가 잘못됐습니다."})
        return 2
    try:
        api = SteamApi(dll, appid)
    except (SteamError, OSError, AttributeError) as e:
        emit({"error": str(e) if isinstance(e, SteamError) else f"steam_api64.dll 을 쓰지 못했습니다({type(e).__name__})."})
        return 1
    try:
        emit({"result": wait_items(api, ids, emit)})
    finally:
        api.close()
    return 0


def worker_cmd() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, WORKER_FLAG]          # 배포판: main.py 가 이 표시를 보고 worker 로 돈다
    tools = str(Path(__file__).resolve().parents[1])
    return [sys.executable, "-c",
            f"import sys; sys.path.insert(0, {tools!r}); from core import steamugc; sys.exit(steamugc.worker_main(sys.argv[1:]))"]


def subscribe(appid: str, ids: list[str], on_event=None, *, dll: Path | None = None, popen=subprocess.Popen) -> dict[str, str]:
    """구독하고 받을 때까지 기다린다. {번호: installed|stalled|timeout|failed}. Steam 에 못 붙으면 SteamError."""
    ids = [str(int(i)) for i in ids]
    if not ids:
        return {}
    dll = dll or find_dll(appid)
    if dll is None:
        raise SteamError("이 PC 에서 쓸 수 있는 steam_api64.dll 을 찾지 못했습니다. 창작마당 페이지에서 직접 구독해 주세요.")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = popen(worker_cmd() + [str(appid), str(dll), *ids], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                 stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", creationflags=flags)
    result, error = None, None
    try:
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if "result" in ev:
                result = ev["result"]
            elif "error" in ev:
                error = ev["error"]
            elif on_event:
                on_event(ev)
    finally:
        proc.stdout.close()
        proc.wait()
    if error:
        raise SteamError(error)
    if result is None:   # worker 가 결과 없이 끝났다(dll 이 죽었다 등)
        return {i: FAILED for i in ids}
    return {i: result.get(i, FAILED) for i in ids}
