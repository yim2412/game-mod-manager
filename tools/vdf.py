"""Valve KeyValues(텍스트 VDF/ACF) 최소 파서.

libraryfolders.vdf · appmanifest_*.acf · appworkshop_*.acf 만 읽으면 되므로
조건부 블록(`[$WIN32]`)·#include 같은 확장은 지원하지 않는다.
"""

from __future__ import annotations


def _tokens(text: str):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c == "/" and text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif c in "{}":
            yield c
            i += 1
        elif c == '"':
            i += 1
            buf = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    buf.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
                    i += 2
                else:
                    buf.append(text[i])
                    i += 1
            i += 1
            yield ("s", "".join(buf))
        else:
            # 따옴표 없는 토큰 (드물지만 허용)
            j = i
            while j < n and not text[j].isspace() and text[j] not in '{}"':
                j += 1
            if j == i:
                # 한 글자도 못 읽으면 i 가 그대로라 루프가 끝나지 않는다. 멈추지 말고 실패한다.
                raise ValueError(f"{i}번째 글자 {text[i]!r} 를 읽을 수 없다")
            yield ("s", text[i:j])
            i = j


def loads(text: str) -> dict:
    """키는 소문자로 바꾸지 않는다. 같은 키가 반복되면 뒤의 값이 이긴다."""
    root: dict = {}
    stack = [root]
    key = None
    for tok in _tokens(text):
        if tok == "{":
            if key is None:
                raise ValueError("이름 없는 블록")
            child: dict = {}
            stack[-1][key] = child
            stack.append(child)
            key = None
        elif tok == "}":
            if len(stack) == 1:
                raise ValueError("닫는 괄호가 남는다")
            stack.pop()
            key = None
        else:
            if key is None:
                key = tok[1]
            else:
                stack[-1][key] = tok[1]
                key = None
    if len(stack) != 1:
        raise ValueError("닫히지 않은 블록")
    return root


def load(path) -> dict:
    with open(path, encoding="utf-8", errors="replace") as f:
        return loads(f.read())
