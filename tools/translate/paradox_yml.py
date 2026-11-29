"""Paradox 문구 파일(*_l_<언어>.yml) 읽기·쓰기. 진짜 YAML 이 아니다 — 한 줄에 `키:버전 "문구"`.

실측(빅토리아 3 창작마당 44개, 2026-11-29): 버전 번호 없는 줄 10만+, 문구 안의 이스케이프 안 된 " 184곳,
형식이 깨진 줄 1,221줄. 그래서 첫 따옴표부터 **마지막** 따옴표까지를 문구로 보고, 안 맞는 줄은 건너뛴다(원문이 남는다).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

HEADER_RE = re.compile(r"^\s*l_([a-z_]+):\s*(#.*)?$")
LINE_RE = re.compile(r'^\s*([^\s:#"]+):(\d*)\s*"(.*)"\s*(#[^"]*)?$')
FILE_LANG_RE = re.compile(r"_l_([a-z_]+)\.yml$", re.I)


@dataclass
class Entry:
    key: str
    version: str     # "0" 같은 숫자 또는 ""(없음) — 쓸 때 그대로 돌려준다
    text: str        # 파일에 적힌 그대로(\" \n 이스케이프 포함)


def file_lang(name: str) -> str | None:
    m = FILE_LANG_RE.search(name)
    return m.group(1).lower() if m else None


def parse(text: str) -> tuple[str | None, list[Entry], int]:
    """(헤더 언어, 항목들, 건너뛴 줄 수)."""
    lang, out, skipped = None, [], 0
    # 실제 파일은 전부 BOM 으로 시작한다. 안 벗기면 첫 줄 헤더가 안 맞아 언어를 못 읽는다(처음 짠 판이 그랬다)
    for ln in text.lstrip("﻿").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        h = HEADER_RE.match(ln)
        if h and lang is None:
            lang = h.group(1)
            continue
        m = LINE_RE.match(ln)
        if not m:
            skipped += 1
            continue
        out.append(Entry(m.group(1), m.group(2), m.group(3)))
    return lang, out, skipped


def escape_quotes(text: str) -> str:
    """번역기가 넣은 따옴표(") 를 이스케이프한다. 이미 \" 인 것은 그대로."""
    return re.sub(r'(?<!\\)"', r'\\"', text)


def dump(lang: str, entries: list[Entry]) -> str:
    """BOM 은 쓰는 쪽(safeio)이 아니라 여기서 붙인다 — Paradox 는 BOM 없는 UTF-8 문구 파일을 못 읽는다."""
    lines = [f"l_{lang}:"]
    lines += [f' {e.key}:{e.version} "{escape_quotes(e.text)}"' for e in entries]
    return "﻿" + "\n".join(lines) + "\n"
