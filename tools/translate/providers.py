"""번역기. 각자 자기 키를 넣고 쓴다 — Gemini · OpenAI · Claude (DeepL 은 넣지 않기로 했다, 사용자 2026-11-29).

모두 같은 모양: translate(문구들, 원문 언어, 용어집) → 같은 순서·같은 개수의 번역.
문구는 이미 기호가 ⟦n⟧ 로 바뀐 상태로 온다. 기호 검사는 번역기를 믿지 않고 engine 이 한다.
"""

from __future__ import annotations

import json
import re

LANG_NAMES = {"auto": "the source language (detect it per string; names may be English, Chinese, Russian…)", "english": "English", "simp_chinese": "Simplified Chinese", "german": "German", "french": "French",
              "russian": "Russian", "polish": "Polish", "turkish": "Turkish", "spanish": "Spanish",
              "braz_por": "Brazilian Portuguese", "japanese": "Japanese"}


class ProviderError(RuntimeError):
    """사람이 읽는 말을 담는다(입구가 그대로 보여 준다)."""


class AuthError(ProviderError):
    pass


class QuotaExceeded(ProviderError):
    def __init__(self, msg: str, daily: bool, retry_after: float | None = None):
        super().__init__(msg)
        self.daily = daily              # True: 오늘은 끝(내일 이어서) · False: 잠깐 기다리면 된다
        self.retry_after = retry_after


class Provider:
    name = "base"

    def __init__(self, model: str = ""):
        self.model = model

    def translate(self, items: list[str], src_lang: str, glossary: list[tuple[str, str]]) -> list[str]:
        raise NotImplementedError


def build_prompt(items: list[str], src_lang: str, glossary: list[tuple[str, str]]) -> str:
    lang = LANG_NAMES.get(src_lang, src_lang)
    gl = "\n".join(f"- {en} => {ko}" for en, ko in glossary) or "(none)"
    return (
        f"You translate video game mod text from {lang} to Korean for Korean players.\n"
        "Rules:\n"
        "1. Markers like ⟦0⟧ ⟦1⟧ are game code. Keep every marker exactly once, unchanged. You may move them to fit Korean word order.\n"
        "2. Use the official glossary terms below when the source term appears.\n"
        "3. Natural Korean as used in Korean releases of strategy games. Keep proper nouns that have no Korean form.\n"
        "4. Reply with ONLY a JSON array of strings: same count and order as the input array. No comments.\n"
        f"Glossary (source => Korean):\n{gl}\n\n"
        f"Input JSON array ({len(items)} strings):\n{json.dumps(items, ensure_ascii=False)}"
    )


def parse_reply(text: str, n: int) -> list[str]:
    """모델 답에서 JSON 배열을 꺼낸다. 코드 울타리(```)를 둘러도 된다. 개수가 다르면 ProviderError."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    i, j = t.find("["), t.rfind("]")
    if i < 0 or j < i:
        raise ProviderError("번역기 답에서 목록을 찾지 못했습니다")
    try:
        arr = json.loads(t[i:j + 1])
    except ValueError as e:
        raise ProviderError(f"번역기 답을 읽지 못했습니다({e})") from e
    if not isinstance(arr, list) or len(arr) != n or not all(isinstance(x, str) for x in arr):
        raise ProviderError(f"번역기 답의 개수가 다릅니다(보낸 것 {n}, 받은 것 {len(arr) if isinstance(arr, list) else '?'})")
    return arr


class FakeProvider(Provider):
    """테스트·시연용. 네트워크를 쓰지 않는다. fn 으로 답을 정한다(기본: 앞에 '번역:' 을 붙인다)."""

    name = "fake"

    def __init__(self, fn=None, model: str = "fake-1"):
        super().__init__(model)
        self.fn = fn or (lambda s: "번역:" + s)
        self.calls: list[tuple[list[str], list[tuple[str, str]]]] = []

    def translate(self, items, src_lang, glossary):
        self.calls.append((list(items), list(glossary)))
        return [self.fn(s) for s in items]
