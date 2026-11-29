"""설치된 게임과 모드를 읽어 state/games.json 에 쓴다. 읽기만 하고 게임 파일은 건드리지 않는다.

    python tools/scan_games.py            # 스캔 + 요약
    python tools/scan_games.py --quiet    # [OK]/[FAIL] 만
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vdf  # noqa: E402
from core import catalog as catalog_mod, fork, paths  # noqa: E402

CATALOG = paths.CATALOG
OUT = paths.STATE / "games.json"
DEV_ROOT = paths.DEV_ROOT
steam_path = paths.steam_path  # 테스트가 바꿔 끼운다

EPIC_MANIFESTS = Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests")
STEAM_TOOL_APPIDS = {"228980"}  # Steamworks Common Redistributables

# 모드 이름을 읽을 파일: meta 종류 -> [(glob, 정규식)]. 앞에서부터 먼저 맞는 것.
META_FILES: dict[str, list[tuple[str, str]]] = {
    "rimworld": [("About/About.xml", r"<name>\s*(.*?)\s*</name>")],
    "zomboid": [("mods/*/mod.info", r"^name\s*=\s*(.+)$"),
                ("mods/*/*/mod.info", r"^name\s*=\s*(.+)$"),
                ("mod.info", r"^name\s*=\s*(.+)$")],
    "civ6": [("*.modinfo", r"<Name>\s*(.*?)\s*</Name>")],
    "klei_dst": [("modinfo.lua", r"""^\s*name\s*=\s*["'](.*?)["']""")],
    "klei_oni": [("mod.yaml", r"^title:\s*['\"]?(.*?)['\"]?\s*$")],
    "paradox": [(".metadata/metadata.json", r'"name"\s*:\s*"(.*?)"'),
                ("descriptor.mod", r'^name\s*=\s*"(.*?)"')],
    "darkest": [("project.xml", r"<Title>\s*(.*?)\s*</Title>")],
    "wallpaper": [("project.json", r'"title"\s*:\s*"(.*?)"')],
    "pak": [],
}
MAX_READ = 256 * 1024  # 메타 파일은 작다. 큰 파일을 통째로 읽지 않게.


# ---------- 모드 이름 ----------

def _match(text: str, pattern: str) -> str | None:
    m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return m.group(1).strip() if m else None


def _read_head(p: Path) -> str:
    with open(p, "rb") as f:
        return f.read(MAX_READ).decode("utf-8-sig", errors="replace")


def mod_title(folder: Path, meta: str) -> str | None:
    rules = META_FILES.get(meta, [])
    for glob, pattern in rules:
        for f in sorted(folder.glob(glob)):
            if f.is_file():
                t = _match(_read_head(f), pattern)
                if t:
                    return t
    # Klei 옛 창작마당 항목은 <숫자>_legacy.bin(zip) 한 파일이다.
    for b in folder.glob("*_legacy.bin"):
        try:
            with zipfile.ZipFile(b) as z:
                for glob, pattern in rules:
                    base = glob.rsplit("/", 1)[-1]
                    for name in z.namelist():
                        if name.rsplit("/", 1)[-1] == base:
                            t = _match(z.read(name)[:MAX_READ].decode("utf-8-sig", errors="replace"), pattern)
                            if t:
                                return t
        except (zipfile.BadZipFile, OSError):
            pass
    paks = sorted(folder.glob("*.pak"))
    if paks:
        return paks[0].stem
    return None


# ---------- Steam ----------

def steam_libraries(steam: Path) -> list[Path]:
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


def workshop_items(lib: Path, appid: str, meta: str) -> list[dict]:
    acf = lib / "steamapps" / "workshop" / f"appworkshop_{appid}.acf"
    content = lib / "steamapps" / "workshop" / "content" / appid
    installed = {}
    if acf.exists():
        installed = vdf.load(acf).get("AppWorkshop", {}).get("WorkshopItemsInstalled", {})
    ids = set(installed) | ({d.name for d in content.iterdir() if d.is_dir()} if content.exists() else set())
    items = []
    for wid in sorted(ids, key=lambda s: int(s) if s.isdigit() else 0):
        info = installed.get(wid, {}) if isinstance(installed.get(wid), dict) else {}
        folder = content / wid
        item = {"id": wid, "title": None, "on_disk": folder.exists()}
        try:
            if folder.exists():
                item["title"] = mod_title(folder, meta)
        except Exception as e:  # 한 건 실패가 나머지를 날리지 않게
            item["error"] = f"{type(e).__name__}: {e}"
        if info.get("size"):
            item["size_mb"] = round(int(info["size"]) / 2**20, 1)
        if info.get("timeupdated"):
            item["timeupdated"] = int(info["timeupdated"])
            item["updated"] = time.strftime("%Y-%m-%d", time.localtime(item["timeupdated"]))
        items.append(item)
    return items


def steam_games(steam: Path) -> list[dict]:
    games = []
    for lib in steam_libraries(steam):
        for acf in sorted((lib / "steamapps").glob("appmanifest_*.acf")):
            try:
                st = vdf.load(acf).get("AppState", {})
            except Exception as e:
                games.append({"platform": "steam", "manifest": str(acf), "error": f"{type(e).__name__}: {e}"})
                continue
            appid = st.get("appid", "")
            if appid in STEAM_TOOL_APPIDS:
                continue
            games.append({
                "platform": "steam",
                "appid": appid,
                "name": st.get("name"),
                "install_dir": str(lib / "steamapps" / "common" / st.get("installdir", "")),
                "size_gb": round(int(st.get("SizeOnDisk", 0) or 0) / 2**30, 1),
                "_lib": lib,
            })
    return games


# ---------- Epic ----------

def epic_games() -> list[dict]:
    out = []
    if not EPIC_MANIFESTS.exists():
        return out
    for f in sorted(EPIC_MANIFESTS.glob("*.item")):
        try:
            j = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            out.append({"platform": "epic", "manifest": str(f), "error": f"{type(e).__name__}: {e}"})
            continue
        out.append({
            "platform": "epic",
            "appid": j.get("AppName"),
            "name": j.get("DisplayName"),
            "install_dir": j.get("InstallLocation"),
        })
    return out


# ---------- 조립 ----------

def local_mods(dirs: list[Path], meta: str) -> list[dict]:
    out = []
    for d in dirs:
        if not d.exists():
            continue
        for sub in sorted(p for p in d.iterdir() if p.is_dir()):
            item = {"dir": str(d), "folder": sub.name, "title": None}
            if os.path.isjunction(sub):
                item["link_to"] = str(fork.link_target(sub))  # dev/ 수정본으로 가는 링크
            try:
                item["title"] = mod_title(sub, meta)
            except Exception as e:
                item["error"] = f"{type(e).__name__}: {e}"
            out.append(item)
    return out


def forks_of(slug: str, workshop: list[dict]) -> list[dict]:
    current = {w["id"]: w.get("timeupdated") for w in workshop}
    out = []
    for d in fork.list_forks(slug, DEV_ROOT):
        try:
            m = fork.read_meta(d)
            wid = m.get("origin_workshop_id")
            out.append({"dir": str(d), "origin_workshop_id": wid, "origin_title": m.get("origin_title"),
                        "stale": fork.is_stale(d, current.get(wid)), "origin_subscribed": wid in current})
        except Exception as e:
            out.append({"dir": str(d), "error": f"{type(e).__name__}: {e}"})
    return out


def scan() -> dict:
    catalog = catalog_mod.load(CATALOG)
    no_mods = catalog_mod.no_mods(catalog)
    known = catalog.get("games", {})
    steam = steam_path()
    ph = paths.placeholders(steam)

    games = (steam_games(steam) if steam else []) + epic_games()
    for g in games:
        lib = g.pop("_lib", None)
        appid = g.get("appid") or ""
        g["anticheat_no_mods"] = appid in no_mods
        entry = known.get(appid)
        if not entry:
            continue
        meta = entry.get("meta", "")
        g["slug"] = entry.get("slug")
        g["load_config"] = entry.get("load_config", "").format(**ph) if "{" in entry.get("load_config", "") else entry.get("load_config")
        if lib is not None:
            g["workshop"] = workshop_items(lib, appid, meta)
        g["local_mods"] = local_mods([paths.expand(t, ph) for t in entry.get("local_mod_dirs", [])], meta)
        g["forks"] = forks_of(g["slug"], g.get("workshop", []))

    return {
        "scanned_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "steam_path": str(steam) if steam else None,
        "documents": ph["documents"],
        "games": games,
    }


def main() -> int:
    quiet = "--quiet" in sys.argv
    result = scan()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    games = result["games"]
    errors = [g for g in games if "error" in g]
    managed = [g for g in games if "slug" in g]
    ws_total = sum(len(g.get("workshop", [])) for g in managed)
    ws_untitled = sum(1 for g in managed for w in g.get("workshop", []) if w.get("on_disk") and not w.get("title"))
    item_errors = sum(1 for g in managed for w in g.get("workshop", []) + g.get("local_mods", []) if "error" in w)

    if not quiet:
        print(f"{'게임':<34} {'창작마당':>8} {'이름없음':>8} {'로컬':>5}")
        for g in managed:
            ws = g.get("workshop", [])
            un = sum(1 for w in ws if w.get("on_disk") and not w.get("title"))
            print(f"{(g.get('name') or '')[:34]:<34} {len(ws):>8} {un:>8} {len(g.get('local_mods', [])):>5}")
        print()

    ok = True

    def check(cond: bool, msg: str):
        nonlocal ok
        print(("[OK]   " if cond else "[FAIL] ") + msg)
        ok = ok and cond

    check(result["steam_path"] is not None, f"Steam 경로: {result['steam_path']}")
    check(len(games) > 0, f"게임 {len(games)}개 (Steam {sum(g['platform']=='steam' for g in games)}, Epic {sum(g['platform']=='epic' for g in games)})")
    check(not errors, f"매니페스트 파싱 실패 {len(errors)}건")
    check(len(managed) > 0, f"모드 관리 대상 {len(managed)}개 · 창작마당 {ws_total}개")
    check(item_errors == 0, f"모드 항목 읽기 실패 {item_errors}건")
    # 이름을 못 읽은 항목은 실패가 아니라 정보다(구조가 다른 모드가 있다). 숫자를 보고 판단한다.
    print(f"[정보] 이름을 못 읽은 창작마당 항목 {ws_untitled}개")
    forks = [(g["slug"], f) for g in managed for f in g.get("forks", [])]
    print(f"[정보] 수정본 {len(forks)}개")
    for slug, f in forks:
        if f.get("error"):
            print(f"[FAIL] 수정본 읽기 실패 {slug}: {f['dir']} {f['error']}")
            ok = False
        elif f["stale"]:
            print(f"[주의] 원본이 수정본보다 새로움: {slug} {f['origin_title']} ({f['origin_workshop_id']})")
        elif not f["origin_subscribed"]:
            # 규칙은 "원본 구독 유지"다. 구독이 없으면 업데이트를 감지할 수 없다
            print(f"[주의] 원본 구독 없음 → 원본 업데이트를 알 수 없음: {slug} {f['origin_title']}")
    print(f"[정보] 저장: {OUT}")
    return 0 if ok else 1


if __name__ == "__main__":
    # 남의 PC 콘솔(CP949)은 줄표 같은 글자를 못 찍는다. 그 한 글자 때문에 명령 전체가 죽지 않게 한다
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="replace")
    sys.exit(main())
