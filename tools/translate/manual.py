"""대화로 번역하기: 보낼 문구를 파일로 내보내고, 번역(키 → 번역)을 받아 같은 검사를 거쳐 번역 기억에 넣는다.

사용자 PC 에서 Claude(이 저장소를 다루는 Claude Code)가 직접 번역할 때 쓴다 — API 결제 없이 구독 사용량만 든다
(2026-11-29 사용자 결정). 다른 사람 PC 는 프로그램의 번역기(Gemini 등)를 쓴다.
기호는 내보낼 때 ⟦n⟧ 로 바꿔 두고, 가져올 때 engine 과 똑같이 tokens.restore 로 검사한다 — 손으로 번역해도 기호가 깨지면 안 들어간다.

⟦n⟧ 번호는 **문구마다** 나오는 순서다. 첫 실전(Grappes, 2026-11-29)에서 문구 넷의 ⟦0⟧ 이 다 같은 기호라고 착각해
두 문구의 '승무원'과 '수병'을 뒤바꿨다(개수는 맞아 검사를 통과했다). 그래서 문구마다 표시 → 원래 기호 표를 같이 내보낸다.
"""

from __future__ import annotations

import json
from pathlib import Path

from core import safeio

from . import glossary as gloss
from . import tokens

PROVIDER, MODEL = "claude-code", "대화"
RULES = ("⟦n⟧ 표시는 게임 기호이고 번호는 문구마다 따로다 — 각 문구의 tokens 에서 무슨 기호인지 보고 옮긴다. "
         "각 표시를 정확히 한 번씩, 바꾸지 말고 남긴다(한국어 어순에 맞게 옮기는 것은 된다). "
         "glossary 의 공식 용어를 쓰되 문맥에 안 맞으면 따르지 않는다. 답은 {키: 번역} JSON.")


def export(items, src_lang: str | None, title: str, terms: dict[str, str], out: Path, limit: int | None = None,
           offset: int = 0) -> tuple[Path, int]:
    """items: engine.Item 목록(보낼 것). 문구마다 원문·보호된 문구·표시표를 적는다."""
    items = list(items)[offset: offset + limit if limit else None]
    picked = gloss.pick(terms, [it.src for it in items], limit=300, lang=src_lang or "english")
    data = {"title": title, "src_lang": src_lang, "rules": RULES, "glossary": picked,
            "items": {it.key: {"text": it.protected, "tokens": {f"{tokens.MARK_L}{i}{tokens.MARK_R}": t
                                                                for i, t in enumerate(it.toks)}}
                      for it in items}}
    safeio.write_text_atomic(Path(out), json.dumps(data, ensure_ascii=False, indent=1))
    return Path(out), len(items)


def import_answers(answers: dict[str, str], entries: dict, memory, pattern=tokens.PARADOX) -> tuple[int, dict[str, str], list[str]]:
    """(넣은 수, 실패 {키: 이유}, 모르는 키). entries 는 지금 원문(키 → .text).

    이미 번역 기억에 있는 키도 받는다 — 고쳐 넣기. 원문에 없는 키(원문이 바뀌었거나 오타)는 넣지 않는다.
    """
    ok, failed, unknown = 0, {}, []
    for key, ko in answers.items():
        e = entries.get(key)
        if e is None:
            unknown.append(key)
            continue
        if not isinstance(ko, str) or not ko.strip():
            failed[key] = "빈 번역"
            memory.fail(key, e.text, "빈 번역")
            continue
        try:
            _prot, toks = tokens.protect(e.text, pattern)
            memory.put(key, e.text, tokens.restore(ko, toks), PROVIDER, MODEL)
            ok += 1
        except tokens.TokenMismatch as err:
            failed[key] = str(err)
            memory.fail(key, e.text, str(err))
    memory.save()
    return ok, failed, unknown
