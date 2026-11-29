"""게임 기호 보호. 보내기 전에 ⟦0⟧ ⟦1⟧ … 로 바꾸고, 받은 뒤 되돌리고, 하나라도 빠지거나 늘면 그 문구는 쓰지 않는다.

기호가 깨지면 게임 화면이 망가지거나(빈칸·원문 노출) 스크립트 오류가 난다. 번역기를 믿지 않고 여기서 막는다.
순서는 바뀌어도 된다(한국어 어순).
"""

from __future__ import annotations

import re
from collections import Counter

MARK_L, MARK_R = "⟦", "⟧"
MARK_RE = re.compile(r"⟦(\d+)⟧")

# 빅토리아 3(Jomini) 실측: $VAR$ 2,467 · [스크립트] 4,348 · #서식 6,685 · @아이콘! 818 · \n 1,982 (창작마당 44개)
# #bold … #! 사이 글은 번역 대상이라 여는 표시·닫는 표시만 지킨다
PARADOX = re.compile(
    r"\$[^$\s]+\$"                 # $VARIABLE$ · $VAL|+=$
    r"|\[[^\[\]]*\]"               # [GetName] · [Concept('x','y')]  (중첩은 바깥 [] 가 안쪽까지 못 덮는다 → 안쪽만 보호돼도 깨지지 않는다)
    r"|#[A-Za-z_][A-Za-z0-9_;:]* ?"  # #bold · #v · #indent_newline:2
    r"|#!"                         # 서식 닫기
    r"|@[A-Za-z0-9_]+!"            # @money!
    r"|\\n|\\\"|\\t"               # 이스케이프
    r"|%[a-z]"                     # 드물게 쓰는 서식 문자
)


# 문명 6 실측(창작마당 153개): [ICON_x] 3,432 · [NEWLINE] 2,500 · {1_Num} 445 · [COLOR..]/[ENDCOLOR] 216 · {LOC_..} 296
CIV6 = re.compile(
    r"\{[^{}]*\}"                  # {1_Num} · {1_Num : number #} · {LOC_X}
    r"|\[[^\[\]]*\]"               # [ICON_Gold] · [NEWLINE] · [COLOR_Red] … [ENDCOLOR]
    r"|%\d*[sd]"                   # 드문 printf 꼴
)


class TokenMismatch(ValueError):
    pass


def protect(text: str, pattern: re.Pattern = PARADOX) -> tuple[str, list[str]]:
    toks: list[str] = []

    def sub(m):
        toks.append(m.group(0))
        return f"{MARK_L}{len(toks) - 1}{MARK_R}"

    if MARK_L in text or MARK_R in text:
        raise TokenMismatch("원문에 보호 표시 글자가 이미 있다")
    return pattern.sub(sub, text), toks


def restore(translated: str, toks: list[str]) -> str:
    """표시가 정확히 한 번씩 다 있을 때만 되돌린다. 아니면 TokenMismatch."""
    found = Counter(int(n) for n in MARK_RE.findall(translated))
    want = Counter(range(len(toks)))
    if found != want:
        missing = sorted(set(want) - set(found))
        extra = sorted(k for k, c in found.items() if c != want.get(k, 0))
        raise TokenMismatch(f"기호가 맞지 않는다(빠짐 {missing}, 남거나 늘어남 {extra})")
    if MARK_L in MARK_RE.sub("", translated) or MARK_R in MARK_RE.sub("", translated):
        raise TokenMismatch("깨진 보호 표시가 남았다")
    return MARK_RE.sub(lambda m: toks[int(m.group(1))], translated)


def only_tokens(text: str, pattern: re.Pattern = PARADOX) -> bool:
    """기호와 공백뿐인 문구(예: "@icon!", "$X$") — 번역할 것이 없다."""
    return not re.search(r"[^\W\d_]", pattern.sub("", text))
