"""번역 진행: 계획(무엇을 몇 번에 보낼지) → 묶음마다 보내기 → 기호 검사 → 번역 기억 저장.

- 묶음 하나가 끝날 때마다 저장한다. 끊겨도(창 닫기·한도·오류) 다음에 남은 것만 보낸다.
- 하루 한도(QuotaExceeded.daily)에서는 멈추고 "내일 이어서". 잠깐 막힘은 기다렸다 다시(상한 있음).
- 키 오류(AuthError)는 곧바로 올린다 — 다시 시도해도 같다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from core import settings

from . import glossary as gloss
from . import tokens
from .memory import Memory
from .providers import AuthError, ProviderError, QuotaExceeded


@dataclass
class Item:
    key: str
    src: str
    protected: str
    toks: list[str]


@dataclass
class Plan:
    src_lang: str | None
    items: list[Item] = field(default_factory=list)
    batches: list[list[Item]] = field(default_factory=list)
    reused: int = 0            # 번역 기억에 이미 있음(원문 그대로)
    tokens_only: int = 0       # 기호뿐이라 번역할 것이 없음
    korean_done: int = 0       # 원본에 이미 진짜 한국어
    unreadable: int = 0        # 원문에 보호 표시 글자가 있어 못 보냄
    chars: int = 0

    @property
    def requests(self) -> int:
        return len(self.batches)


@dataclass
class Result:
    ok: int = 0
    failed: int = 0
    batches_done: int = 0
    stopped: str | None = None     # 멈춘 이유(사람 말). None 이면 끝까지 했다


def _batches(items: list[Item]) -> list[list[Item]]:
    out, cur, chars = [], [], 0
    for it in items:
        if cur and (len(cur) >= settings.TRANSLATE_BATCH_ITEMS or chars + len(it.protected) > settings.TRANSLATE_BATCH_CHARS):
            out.append(cur)
            cur, chars = [], 0
        cur.append(it)
        chars += len(it.protected)
    if cur:
        out.append(cur)
    return out


def make_plan(src_lang: str | None, entries: dict, memory: Memory, korean_done: int = 0,
              pattern=tokens.PARADOX) -> Plan:
    """entries: 키 → 원문 항목(.text). 번역 기억에 있는 것·기호뿐인 것은 보내지 않는다."""
    p = Plan(src_lang=src_lang, korean_done=korean_done)
    for key, e in entries.items():
        if tokens.only_tokens(e.text, pattern):
            p.tokens_only += 1
            continue
        if memory.done(key, e.text) is not None:
            p.reused += 1
            continue
        try:
            prot, toks = tokens.protect(e.text, pattern)
        except tokens.TokenMismatch:
            p.unreadable += 1
            continue
        p.items.append(Item(key, e.text, prot, toks))
        p.chars += len(e.text)
    p.batches = _batches(p.items)
    return p


def run(plan: Plan, provider, memory: Memory, glossary: dict[str, str], progress=None, stop=None, sleep=time.sleep) -> Result:
    r = Result()
    for batch in plan.batches:
        if stop is not None and stop():
            r.stopped = "멈춤을 눌러 멈췄습니다. 다음에 남은 것부터 이어서 합니다."
            break
        terms = gloss.pick(glossary, [it.src for it in batch], lang=plan.src_lang or "english")
        outs = None
        for attempt in range(settings.TRANSLATE_RETRIES + 1):
            try:
                outs = provider.translate([it.protected for it in batch], plan.src_lang or "english", terms)
                break
            except QuotaExceeded as q:
                if q.daily or attempt == settings.TRANSLATE_RETRIES:
                    r.stopped = str(q) if q.daily else f"번역 서비스가 계속 바빠서 멈췄습니다: {q}"
                    break
                sleep(min(q.retry_after or 5 * 2 ** attempt, settings.TRANSLATE_RETRY_WAIT_MAX_S))
            except AuthError:
                memory.save()
                raise
            except ProviderError as e:
                if attempt == settings.TRANSLATE_RETRIES:
                    r.stopped = f"번역 서비스 오류로 멈췄습니다: {e}"
                    break
                sleep(min(5 * 2 ** attempt, settings.TRANSLATE_RETRY_WAIT_MAX_S))
        if outs is None:
            break
        for it, out in zip(batch, outs):
            try:
                memory.put(it.key, it.src, tokens.restore(out, it.toks), provider.name, provider.model)
                r.ok += 1
            except tokens.TokenMismatch as e:
                memory.fail(it.key, it.src, str(e))   # 원문이 그대로 남는다. 다음 번에 다시 보낸다
                r.failed += 1
        memory.save()
        r.batches_done += 1
        if progress is not None:
            progress(r.batches_done, len(plan.batches), r.ok, r.failed)
    memory.save()
    return r


def translated(entries: dict, memory: Memory) -> dict[str, str]:
    """원문이 그대로이고 번역에 성공한 키 → 번역."""
    out = {}
    for k, e in entries.items():
        ko = memory.done(k, e.text)
        if ko is not None:
            out[k] = ko
    return out
