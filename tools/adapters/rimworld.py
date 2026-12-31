"""림월드: %USERPROFILE%\\AppData\\LocalLow\\Ludeon Studios\\RimWorld by Ludeon Studios\\Config\\ModsConfig.xml (2026-11-29 실측).

- <activeMods> 의 <li> 순서가 곧 로드 순서다. 값은 packageId 를 소문자로 쓴다(진짜 파일: ludeon.rimworld).
- 파일 모양: UTF-8 BOM · CRLF · 마지막 줄바꿈 없음 · 들여쓰기 2칸. 다시 만들지 않고 <activeMods> 부분만 바꿔
  나머지 글자는 그대로 둔다(게임이 읽는 다른 칸 — version·knownExpansions — 을 건드리지 않는다).
- 모드 정보는 각 모드 폴더의 About/About.xml: packageId·name·supportedVersions·modDependencies(ByVersion)·
  loadAfter/loadBefore·incompatibleWith. 본편·DLC 는 게임 폴더 Data/*, 창작마당은 workshop/content/294100/*.
- 같은 packageId 가 로컬과 창작마당에 둘 다 있으면 게임은 창작마당 쪽을 "<id>_steam" 으로 부른다 — 같게 한다.
- 본편(ludeon.rimworld)은 끌 수 없다(없으면 게임이 못 뜬다). 맨 앞에 고정하지는 않는다 — Harmony 처럼 본편보다 앞에 오는 모드가 있다.
- 켤 때 자리는 About.xml 의 loadAfter/loadBefore 를 지키게 잡는다(sort_load_order).
- 공유 코드/프리셋은 코드 순서대로 쓴다(보낸 사람의 순서).
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from core import adapter, safeio
from core.adapter import OTHER, Mod, State

CORE = "ludeon.rimworld"
# 본편·DLC 의 About.xml 에는 <name> 이 없다(본편 실측) — 알아보기 쉬운 이름으로
OFFICIAL_NAMES = {CORE: "RimWorld 본편", "ludeon.rimworld.royalty": "Royalty (DLC)",
                  "ludeon.rimworld.ideology": "Ideology (DLC)", "ludeon.rimworld.biotech": "Biotech (DLC)",
                  "ludeon.rimworld.anomaly": "Anomaly (DLC)", "ludeon.rimworld.odyssey": "Odyssey (DLC)"}
ABOUT = Path("About") / "About.xml"
ACTIVE_RE = re.compile(r"(?P<ind>[ \t]*)<activeMods\s*/>|(?P<ind2>[ \t]*)<activeMods>.*?</activeMods>", re.S)
VERSION_RE = re.compile(r"<version>\s*(\d+)\.(\d+)")
GAME_VERSION_RE = re.compile(r"\s*(\d+)\.(\d+)")
INDENT = "  "


class RimWorldError(adapter.AdapterError):
    pass


def _lis(el, tag: str) -> list[str]:
    node = el.find(tag) if el is not None else None
    return [(li.text or "").strip() for li in node.findall("li")] if node is not None else []


def _dep_ids(el, tag: str, version: str | None) -> list[str]:
    """<modDependencies><li><packageId>…  + 판별 <modDependenciesByVersion><v1.6><li><packageId>…"""
    out = []
    node = el.find(tag)
    if node is not None:
        out += [(li.findtext("packageId") or "").strip().lower() for li in node.findall("li")]
    by = el.find(tag + "ByVersion")
    if by is not None and version:
        v = by.find("v" + version)
        if v is not None:
            out += [(li.findtext("packageId") or "").strip().lower() for li in v.findall("li")]
    return [x for x in dict.fromkeys(out) if x]


def _by_version_lis(el, tag: str, version: str | None) -> list[str]:
    out = _lis(el, tag)
    by = el.find(tag + "ByVersion")
    if by is not None and version:
        v = by.find("v" + version)
        if v is not None:
            out += [(li.text or "").strip() for li in v.findall("li")]
    return [x.lower() for x in dict.fromkeys(out) if x]


def read_about(folder: Path, version: str | None) -> dict | None:
    """About.xml → 정보. packageId 가 없거나 못 읽으면 None(게임도 1.1 부터는 packageId 없는 모드를 못 쓴다)."""
    f = folder / ABOUT
    try:
        root = ET.fromstring(f.read_bytes())
    except (OSError, ET.ParseError):
        return None
    pkg = (root.findtext("packageId") or "").strip()
    if not pkg:
        return None
    return {
        "pkg": pkg,
        "name": (root.findtext("name") or "").strip() or pkg,
        "versions": [v for v in _lis(root, "supportedVersions") if v],
        "deps": _dep_ids(root, "modDependencies", version),
        "after": _by_version_lis(root, "loadAfter", version) + _lis_lower(root, "forceLoadAfter"),
        "before": _by_version_lis(root, "loadBefore", version) + _lis_lower(root, "forceLoadBefore"),
        "incompatible": _by_version_lis(root, "incompatibleWith", version),
    }


def _lis_lower(el, tag: str) -> list[str]:
    return [x.lower() for x in _lis(el, tag) if x]


def sort_load_order(active: list[str], rules: dict[str, tuple[list[str], list[str]]]) -> list[str]:
    """켜진 모드만 놓고 '뒤에 와야 함/앞에 와야 함'을 지키는 순서. 지금 순서를 최대한 그대로 둔다(안정 위상 정렬).

    규칙이 서로 꼬이면(순환) 남은 모드는 지금 순서대로 붙인다 — 멈추거나 모드를 빼지 않는다.
    """
    import heapq
    idx = {m: i for i, m in enumerate(active)}
    succ: dict[str, set[str]] = {m: set() for m in active}
    indeg = {m: 0 for m in active}

    def edge(a, b):           # a 가 b 보다 앞
        if a in idx and b in idx and a != b and b not in succ[a]:
            succ[a].add(b)
            indeg[b] += 1

    for m in active:
        after, before = rules.get(m, ([], []))
        for a in after:
            edge(a, m)
        for b in before:
            edge(m, b)
    heap = [(idx[m], m) for m in active if indeg[m] == 0]
    heapq.heapify(heap)
    out = []
    while heap:
        _, m = heapq.heappop(heap)
        out.append(m)
        for n in succ[m]:
            indeg[n] -= 1
            if indeg[n] == 0:
                heapq.heappush(heap, (idx[n], n))
    if len(out) < len(active):                       # 순환: 남은 것은 지금 순서대로
        out += [m for m in active if m not in set(out)]
    return out


COLONY, COMBAT, BUILD, AUTO, UI, ART, PERF, TEXT, BASE, OFFICIAL = KINDS = (
    "정착민·생활", "전투", "건설·물건", "자동화·편의", "화면·정보", "그래픽·소리", "성능", "번역", "기반(라이브러리)", "본편·DLC")
# 림월드 모드는 대부분 C# 코드(Assemblies)라 파일로는 무엇을 하는지 모른다 → 폴더로 확실한 것만 가르고 나머지는 이름의 낱말로.
# 앞의 것이 먼저다('Melee Animation' 은 그림, 'Nice Bill Tab' 은 화면)
NAME_KINDS = [(re.compile(rx, re.I), k) for rx, k in (
    (r"\b(harmony|hugslib|framework|library|core lib)\b", BASE),
    (r"\b(performance|optimi[sz]\w*|fps)\b", PERF),
    (r"\b(translat\w+|language|korean)\b|한국어|한글", TEXT),
    (r"\b(animations?|textures?|graphics?|music|sounds?|flash|flames|retexture|hair\w*)\b", ART),
    (r"\b(tab|tabs|hud|ui|interface|panel|minimap|menu|preview|visible|clock|camera\w*|bubbles|colou?rs)\b|hud$", UI),
    (r"\b(auto\w*|smart\w*|quick|select|haul|allow|bulk)\b", AUTO),
    (r"\b(combat|weapons?|guns?|melee|raids?|turrets?|armou?r|destroy)\b", COMBAT),
    (r"\b(doors?|construct\w*|furniture|storage|rooms?|walls?|stack|stuff|build\w*)\b", BUILD),
    (r"\b(animals?|apparel|clothes|romance|relations?|food|drugs?|medic\w*|treatment|traits?|races?|colony|colonists?|pawns?)\b", COLONY))]


def kind_of_mod(folder: Path, title: str) -> str | None:
    have = {x.name.lower() for x in folder.iterdir() if x.is_dir()}
    for d in folder.iterdir():           # 판마다 따로 둔 내용(1.6/Assemblies)
        if d.is_dir() and re.fullmatch(r"v?1\.\d|common", d.name, re.I):
            have |= {y.name.lower() for y in d.iterdir() if y.is_dir()}
    content = have & {"assemblies", "defs", "patches", "textures", "sounds", "languages"}
    if content == {"languages"}:
        return TEXT
    if content and content <= {"textures", "sounds", "languages"}:
        return ART
    return next((k for rx, k in NAME_KINDS if rx.search(title)), None)


class RimWorldAdapter(adapter.GameAdapter):
    KINDS = (*KINDS, OTHER)
    ALWAYS_ON = frozenset({CORE})

    def auto_kind(self, m: Mod) -> str | None:
        return OFFICIAL if m.source == "official" else kind_of_mod(m.path, m.title or "")

    # ---------- 경로 ----------
    def config_path(self) -> Path:
        st = self.game.dirs.get("state") or []
        if not st:
            raise RimWorldError("catalog.json 의 rimworld 항목에 dirs.state(ModsConfig.xml)가 없다")
        return st[0]

    def state_files(self) -> list[Path]:
        return [self.config_path()]

    def _roots(self) -> list[tuple[str, Path]]:
        out = [("official", p) for p in self.game.dirs.get("official", [])]
        out += [("local", p) for p in self.game.local_mod_dirs]
        out += [("workshop", p) for p in self.game.dirs.get("workshop", [])]
        return out

    # ---------- 읽기 ----------
    def _config_text(self) -> str:
        try:
            return self.config_path().read_bytes().decode("utf-8-sig")
        except FileNotFoundError:
            raise adapter.MissingStateFile(f"림월드 모드 설정 파일이 없습니다: {self.config_path()} (게임을 한 번 켜면 만들어집니다)")

    def config_version(self, text: str | None = None) -> str | None:
        m = VERSION_RE.search(self._config_text() if text is None else text)
        return f"{m.group(1)}.{m.group(2)}" if m else None

    def game_version(self) -> str | None:
        """설치된 게임의 판(게임 폴더 Version.txt). 없거나 못 읽으면 None."""
        for data in self.game.dirs.get("official", []):
            try:
                m = GAME_VERSION_RE.match((data.parent / "Version.txt").read_text(encoding="utf-8-sig", errors="replace"))
            except OSError:
                continue
            if m:
                return f"{m.group(1)}.{m.group(2)}"
        return None

    def version(self, text: str | None = None) -> str | None:
        """모드가 이 판을 지원하는지 볼 때 쓰는 판. 게임이 오른 뒤 아직 안 켰으면 설정 파일은 옛 판이라 게임 쪽이 먼저다."""
        return self.game_version() or self.config_version(text)

    def outdated(self) -> str | None:
        """설정이 게임보다 옛(다른) 판이면 까닭을, 아니면 None.

        이때 써 봐야 소용없다. 게임이 켜지면서 "Mods config data is from version … Resetting" 하고 목록을 본편만 남긴다(1.6 → 1.7 실측).
        """
        game, cfg = self.game_version(), self.config_version()
        if game and cfg and game != cfg:
            return f"게임은 {game}인데 모드 설정은 {cfg} 판입니다. 게임이 처음 켜질 때 모드 목록을 비웁니다"
        return None

    def _active(self, text: str) -> list[str]:
        try:
            root = ET.fromstring(text)
        except ET.ParseError as e:
            raise RimWorldError(f"ModsConfig.xml 을 읽지 못했습니다(깨졌거나 게임이 쓰는 중): {e}")
        return list(dict.fromkeys(x.lower() for x in _lis(root, "activeMods") if x))

    def read_state(self) -> State:
        text = self._config_text()
        active = self._active(text)
        # "order" 가 있으면 공유 코드가 코드 순서대로 쓴다(share.new_state) — 림월드는 순서가 뜻이 있다
        return State(active, {"order": [[m, True] for m in active], "version": self.version(text)})

    def list_mods(self) -> list[Mod]:
        text = self._config_text()
        ver = self.version(text)
        active = self._active(text)
        pos = {m: i for i, m in enumerate(active)}
        found: list[tuple[str, Path, dict]] = []
        for source, root in self._roots():
            if not root.is_dir():
                continue
            for folder in sorted(p for p in root.iterdir() if p.is_dir()):
                info = read_about(folder, ver)
                if info:
                    found.append((source, folder, info))
        taken: set[str] = set()
        mods: list[Mod] = []
        for source, folder, info in found:      # 공식 → 로컬 → 창작마당 순서라 겹치면 창작마당이 _steam 이 된다
            mid = info["pkg"].lower()
            if mid in taken and source == "workshop":
                mid += "_steam"
            if mid in taken:
                continue
            taken.add(mid)
            wid = folder.name if source == "workshop" and folder.name.isdigit() else None
            title = OFFICIAL_NAMES.get(mid, info["name"]) if source == "official" else info["name"]
            mods.append(Mod(id=mid, title=title, source=source, path=folder, workshop_id=wid,
                            extra={"enabled": mid in pos, "position": pos.get(mid), "info": info}))
        notes = self.notes(mods, State(active, {"version": ver}))
        for m in mods:
            m.extra["note"] = " · ".join(notes[m.id]) or None
        return sorted(mods, key=lambda m: (m.extra["position"] is None, m.extra["position"] or 0,
                                           m.source != "official", (m.title or "").lower()))

    def notes(self, mods: list[Mod], s: State) -> dict[str, list[str]]:
        """주의 칸: 필요한 모드 없음·꺼짐, 이 판 미지원, 켜진 모드끼리 충돌, 순서 어긋남. 게임 없이 About.xml 로."""
        active, ver, out = s.active, s.extra.get("version"), {}
        have = {m.id for m in mods} | {m.id.removesuffix("_steam") for m in mods}
        on = set(active)
        pos = {m: i for i, m in enumerate(active)}
        names = {m.id: m.title for m in mods}
        for m in mods:
            info = m.extra["info"]
            notes = []
            for d in info["deps"]:
                if d not in have:
                    notes.append(f"필요한 모드 없음: {d}")
                elif m.id in on and d not in on and d + "_steam" not in on:
                    notes.append(f"필요한 모드 꺼짐: {names.get(d, d)}")
            if ver and info["versions"] and ver not in info["versions"] and m.source != "official":
                notes.append(f"{ver} 미지원(지원: {', '.join(info['versions'][-3:])})")
            if m.id in on:
                clash = [names.get(x, x) for x in info["incompatible"] if x in on]
                if clash:
                    notes.append("충돌: " + ", ".join(clash))
                late = [names.get(x, x) for x in info["after"] if x in pos and pos[x] > pos[m.id]]
                early = [names.get(x, x) for x in info["before"] if x in pos and pos[x] < pos[m.id]]
                if late:
                    notes.append("이 뒤에 와야 함: " + ", ".join(late))
                if early:
                    notes.append("이 앞에 와야 함: " + ", ".join(early))
            out[m.id] = notes
        old = self.outdated()
        if old and CORE in out:
            out[CORE].insert(0, old + ". 게임을 한 번 켰다 끈 뒤 모드를 켜세요")
        return out

    # ---------- 쓰기 ----------
    def with_changes(self, cur: State, enable=(), disable=()) -> State:
        """켤 모드는 About.xml 의 앞뒤 순서(loadAfter/loadBefore)를 지키는 자리에 둔다.

        처음엔 '맨 뒤에 붙이고 본편은 맨 앞' 이었는데, 진짜 Harmony 가 loadBefore 본편이라 주의가 떴다(실측) —
        본편보다 앞에 오는 모드가 정상으로 있다. 그래서 순서는 고정하지 않고 모드가 적은 대로 맞춘다.
        """
        if CORE in set(disable):
            raise RimWorldError("림월드 본편(Core)은 끌 수 없습니다. 없으면 게임이 뜨지 않습니다.")
        new = super().with_changes(cur, enable, disable)
        rules = {m.id: (m.extra["info"]["after"], m.extra["info"]["before"]) for m in self.list_mods()}
        return State(sort_load_order(new.active, rules), dict(new.extra))

    def normalize(self, s: State) -> State:
        return State(list(dict.fromkeys(s.active)), dict(s.extra))

    def _write_locked(self, new: State, reason: str, expected: State) -> Path:
        old = None if self.running() else self.outdated()      # 켜져 있으면 그 까닭을 먼저 말한다
        if old:
            raise RimWorldError(f"{old}. 게임을 한 번 켰다 끈 뒤 다시 적용하세요.")
        return super()._write_locked(new, reason, expected)

    def _write_state(self, new: State) -> None:
        want = self.normalize(new).active
        if CORE not in want:
            raise RimWorldError("림월드 본편(Core)은 끌 수 없습니다. 없으면 게임이 뜨지 않습니다.")
        raw = self.config_path().read_bytes()
        bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig")
        have = set(self._active(text)) | {m.id for m in self.list_mods()}
        unknown = [m for m in want if m not in have]
        if unknown:
            raise RimWorldError(f"이 PC 에 없는 모드는 켤 수 없습니다: {', '.join(unknown)}")
        m = ACTIVE_RE.search(text)
        if not m:
            raise RimWorldError("ModsConfig.xml 에 <activeMods> 칸이 없어 쓰지 않습니다.")
        nl = "\r\n" if "\r\n" in text else "\n"
        ind = m.group("ind") if m.group("ind") is not None else m.group("ind2")
        block = (f"{ind}<activeMods>{nl}" + "".join(f"{ind}{INDENT}<li>{html.escape(x, quote=False)}</li>{nl}" for x in want)
                 + f"{ind}</activeMods>")
        out = text[:m.start()] + block + text[m.end():]
        safeio.write_bytes_atomic(self.config_path(), (b"\xef\xbb\xbf" if bom else b"") + out.encode("utf-8"))
