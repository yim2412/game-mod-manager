"""모드 공유 코드: 켜 둔 모드 묶음을 글자 한 줄로 주고받는다(2026-11-29 사용자 요청).

코드 = "GMM1-<게임>.<base64url(zlib(JSON))>" (게임 이름에 - 가 있어 본문 앞은 . 으로 나눈다). JSON:
- "e": 켜진 모드(순서 없는 게임은 공식 제외 — 순서 있는 게임은 공식도 자리째). 창작마당 항목은 번호(int), 항목 안 모드가 일부만 켜졌으면 "번호/모드 식별자",
  창작마당이 아닌 모드(로컬)는 게임 식별자(str)
- "o": 1 이면 "e" 가 로드 순서다(빅토리아 3). 0 이면 창작마당 번호를 정렬해 앞 번호와의 차이로 적는다(문명 6, 짧게)
- "x": 꺼 둔 공식 모드(DLC). 공식은 대개 켜져 있어 꺼진 것만 담는다. 이 PC 문명 6 은 켜진 공식 39개 GUID 를
  담으면 2,436자, 꺼진 3개만 담고 번호를 차이로 적으면 약 1,000자였다(실측).

받는 쪽 규칙(사용자: "모드가 없으면 받고, 다른 모드는 해제"):
- 코드에 있는 모드는 켠다. 그 PC 에 없는 창작마당 모드는 missing_workshop 으로 돌려준다(구독은 steamugc).
- 코드에 없는 모드(공식 제외)는 끈다.
- 공식 모드는 "x" 에 있으면 끄고, 아니면 켠다. 다만 받는 쪽에서 미정(None, 문명 6 '기록 없음')인 공식 모드는 그대로 둔다.
  가지고 있지 않은 DLC 가 그렇게 보여서, 켜면 없는 DLC 를 켜게 된다.
"""

from __future__ import annotations

import base64
import json
import re
import zlib
from dataclasses import dataclass, field

from .adapter import GameAdapter, Mod, State

PREFIX = "GMM1"
CODE_RE = re.compile(r"GMM(\d+)-([a-z0-9_-]+?)\.([A-Za-z0-9_-]+)")
WORKSHOP_URL = "https://steamcommunity.com/sharedfiles/filedetails/?id={}"


class ShareError(ValueError):
    pass


def _ordered(mods: list[Mod]) -> bool:
    return any(m.extra.get("position") is not None for m in mods)


def _official(m: Mod) -> bool:
    return m.source == "official"


def _wid(m: Mod) -> str | None:
    w = str(m.workshop_id or "")
    return w if w.isdigit() else None


def encode(slug: str, mods: list[Mod]) -> str:
    """지금 켜진 상태를 코드로.

    창작마당 항목 하나에 모드가 여럿이고 일부만 켜져 있으면(문명 6 에 있다) 번호만으로는 받는 쪽이 전부 켠다.
    그래서 그 항목은 "번호/모드 식별자" 로 켜진 것만 하나씩 담는다(받는 쪽에 없으면 그 번호를 구독한다).
    """
    ordered = _ordered(mods)
    # 순서 있는 게임은 켜진 공식 모드도 자리째 담는다 — 안 담으면 받는 쪽에서 맨 뒤로 밀린다(림월드 본편, 테스트로 발견)
    on = [m for m in mods if m.extra.get("enabled") is True and (ordered or not _official(m))]
    if ordered:
        on.sort(key=lambda m: (m.extra.get("position") is None, m.extra.get("position") or 0))
    per_item: dict[str, list[Mod]] = {}
    for m in mods:
        if _wid(m):
            per_item.setdefault(_wid(m), []).append(m)
    whole = {w for w, ms in per_item.items() if all(x.extra.get("enabled") is True for x in ms)}

    def entry(m):
        w = _wid(m)
        if w is None:
            return m.id
        return int(w) if w in whole else f"{w}/{m.id}"

    entries = list(dict.fromkeys(entry(m) for m in on))
    if not ordered:
        ws = sorted(x for x in entries if isinstance(x, int))
        entries = ([ws[0]] + [b - a for a, b in zip(ws, ws[1:])] if ws else []) + [x for x in entries if isinstance(x, str)]
    data = {"e": entries, "o": int(ordered), "x": sorted(m.id for m in mods if _official(m) and m.extra.get("enabled") is not True)}
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body = base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode("ascii").rstrip("=")
    return f"{PREFIX}-{slug}.{body}"


@dataclass
class Item:
    """코드 한 칸: 창작마당 항목 전체(wid), 항목 안 모드 하나(wid+mod_id), 로컬 모드(mod_id)."""
    wid: str | None
    mod_id: str | None


@dataclass
class Shared:
    slug: str
    items: list[Item]            # 순서 있는 게임이면 로드 순서
    ordered: bool
    official_off: set[str]


def _item(x) -> Item:
    if isinstance(x, int):
        return Item(str(x), None)
    w, sep, mid = x.partition("/")
    if sep and w.isdigit() and mid:
        return Item(w, mid)
    return Item(None, x)


def decode(code: str) -> Shared:
    """사람이 붙여 넣은 글자에서 코드를 찾아 읽는다(앞뒤 글·줄바꿈·공백이 섞여도)."""
    m = CODE_RE.search(re.sub(r"\s+", "", code or ""))
    if not m:
        raise ShareError("공유 코드를 찾지 못했습니다. 'GMM1-' 로 시작하는 글자 전체를 붙여 넣어 주세요.")
    if m.group(1) != PREFIX[3:]:
        raise ShareError(f"이 프로그램이 모르는 형식(GMM{m.group(1)})입니다. 프로그램을 새 버전으로 바꿔 주세요.")
    body = m.group(3)
    try:
        data = json.loads(zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))).decode("utf-8"))
        entries = list(data.get("e") or [])
        ordered = bool(data.get("o"))
        off = {str(x) for x in data.get("x") or []}
    except Exception as e:
        raise ShareError("공유 코드가 잘렸거나 깨졌습니다. 처음부터 끝까지 다시 복사해 주세요.") from e
    if not all(isinstance(x, (int, str)) and not isinstance(x, bool) for x in entries):
        raise ShareError("공유 코드 안의 값이 이상합니다.")
    if not ordered:
        # 창작마당 번호는 앞 번호와의 차이로 적혀 있다
        acc, fixed = 0, []
        for x in entries:
            if isinstance(x, int):
                acc += x
                fixed.append(acc)
            else:
                fixed.append(x)
        entries = fixed
    return Shared(m.group(2), [_item(x) for x in entries], ordered, off)


@dataclass
class Plan:
    enable: list[Mod] = field(default_factory=list)
    disable: list[Mod] = field(default_factory=list)
    missing_workshop: list[str] = field(default_factory=list)   # 이 PC 에 없는 창작마당 번호 → 구독하면 받는다
    missing_other: list[str] = field(default_factory=list)      # 이 PC 에 없는 로컬 모드 — 받을 수 없다
    active: list[str] = field(default_factory=list)             # 적용 후 켜질 모드(순서 있는 게임은 코드 순서)

    def changes(self) -> bool:
        return bool(self.enable or self.disable)


def plan(shared: Shared, slug: str, mods: list[Mod]) -> Plan:
    if shared.slug != slug:
        raise ShareError(f"다른 게임의 코드입니다(코드: {shared.slug}, 지금 고른 게임: {slug}).")
    by_ws: dict[str, list[Mod]] = {}
    for m in mods:
        if _wid(m):
            by_ws.setdefault(_wid(m), []).append(m)
    by_id = {m.id: m for m in mods}
    p = Plan()
    want: list[Mod] = []

    def take(ms):
        for m in ms:
            if m not in want:
                want.append(m)

    for it in shared.items:
        if it.wid and it.mod_id is None:
            if it.wid in by_ws:
                take(by_ws[it.wid])
            elif it.wid not in p.missing_workshop:
                p.missing_workshop.append(it.wid)
        elif it.mod_id in by_id:
            take([by_id[it.mod_id]])
        elif it.wid:
            if it.wid not in p.missing_workshop:
                p.missing_workshop.append(it.wid)
        else:
            p.missing_other.append(it.mod_id)
    for m in mods:
        if _official(m) and m.extra.get("enabled") is not None and m.id not in shared.official_off:
            take([m])
    wanted = {m.id for m in want}
    for m in mods:
        cur = m.extra.get("enabled")
        if m.id in wanted and cur is not True:
            p.enable.append(m)
        elif m.id not in wanted and cur is True:
            p.disable.append(m)
    p.active = [m.id for m in want]
    return p


def new_state(ad: GameAdapter, cur: State, p: Plan) -> State:
    """적용할 상태. 순서 있는 게임(빅토리아 3)은 켜진 모드를 코드 순서대로 둔다(어댑터가 켜질 자리에 그 순서로 채운다)."""
    if "order" in cur.extra:
        return State(list(p.active), dict(cur.extra))
    return ad.with_changes(cur, [m.id for m in p.enable], [m.id for m in p.disable])


def reason(p: Plan) -> str:
    return f"공유 코드 · 켜기 {len(p.enable)} · 끄기 {len(p.disable)}"


def apply(ad: GameAdapter, cur: State, p: Plan):
    """write_state 를 지난다(잠금·실행 중 거부·읽은 뒤 바뀜 거부·백업·재확인·되돌리기 그대로)."""
    return ad.write_state(new_state(ad, cur, p), reason(p), expected=cur)
