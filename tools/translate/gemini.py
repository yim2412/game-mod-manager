"""Gemini (Google AI Studio 키). 2026-11-29 공식 문서로 확인한 것:
  POST https://generativelanguage.googleapis.com/v1beta/models/{모델}:generateContent, 키는 헤더 x-goog-api-key
  답: candidates[].content.parts[].text · 막히면 promptFeedback.blockReason · finishReason MAX_TOKENS
  모델 목록: GET /v1beta/models (models[].name = "models/…", supportedGenerationMethods)
  하루 한도는 태평양 시간 자정에 초기화. 모델별 무료 숫자는 공식 페이지에 없다(AI Studio 에서만) → 숫자를 박지 않는다.
모델 이름이 자주 바뀐다 → 목록에서 고른다(기본: flash-lite 계열 중 가장 새 것).
"""

from __future__ import annotations

import json
import re

from . import http
from .providers import AuthError, Provider, ProviderError, QuotaExceeded, build_prompt, parse_reply

BASE = "https://generativelanguage.googleapis.com/v1beta"


def _headers(key: str) -> dict:
    return {"x-goog-api-key": key, "Content-Type": "application/json"}


def _error(status: int, body: bytes, headers: dict) -> Exception:
    """HTTP 오류 → 사람이 읽는 예외. 응답 본문에 키가 들어 있을 리 없지만 그대로 옮기지 않고 요지만."""
    try:
        err = json.loads(body.decode("utf-8", "replace")).get("error", {})
    except ValueError:
        err = {}
    msg = str(err.get("message", ""))[:200]
    st = str(err.get("status", ""))
    if status in (401, 403) or (status == 400 and ("API key" in msg or st == "INVALID_ARGUMENT" and "key" in msg.lower())):
        return AuthError("Gemini 키가 맞지 않거나 이 키로 쓸 수 없습니다. AI Studio 에서 키를 확인해 주세요.")
    if status == 429:
        text = json.dumps(err)
        daily = bool(re.search(r"PerDay|per day|daily", text, re.I))
        retry = None
        for d in err.get("details", []) or []:
            m = re.match(r"^(\d+(?:\.\d+)?)s$", str(d.get("retryDelay", "")))
            if m:
                retry = float(m.group(1))
        ra = headers.get("retry-after") or headers.get("Retry-After")
        if retry is None and ra and str(ra).isdigit():
            retry = float(ra)
        if daily:
            return QuotaExceeded("오늘의 Gemini 무료 한도에 닿았습니다. 태평양 시간 자정(한국 오후 4~5시)에 풀리면 이어서 번역합니다.",
                                 daily=True, retry_after=retry)
        return QuotaExceeded("Gemini 가 잠깐 요청을 막았습니다(분당 한도)", daily=False, retry_after=retry)
    if status == 404:
        return ProviderError("그 Gemini 모델을 찾을 수 없습니다. 설정에서 모델을 다시 골라 주세요.")
    if status >= 500:
        return ProviderError(f"Gemini 서버 오류({status})")
    return ProviderError(f"Gemini 요청 오류({status}): {msg or st}")


def list_models(key: str, transport=None) -> list[str]:
    """generateContent 를 쓸 수 있는 모델 이름(models/ 를 뗀 것)."""
    out, token = [], None
    for _ in range(20):   # 쪽 넘기기 상한 — 서버가 계속 다음 쪽을 줘도 끝난다
        url = f"{BASE}/models?pageSize=100" + (f"&pageToken={token}" if token else "")
        status, headers, body = (transport or http.request)("GET", url, _headers(key), None)
        if status != 200:
            raise _error(status, body, headers)
        d = json.loads(body.decode("utf-8"))
        for m in d.get("models", []):
            if "generateContent" in (m.get("supportedGenerationMethods") or []):
                out.append(str(m.get("name", "")).removeprefix("models/"))
        token = d.get("nextPageToken")
        if not token:
            break
    return [m for m in out if m]


def _version_key(name: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", name))


def pick_default(models: list[str]) -> str | None:
    """무료 한도가 넉넉한 flash-lite 계열 중 가장 새 것 → 없으면 flash → 없으면 첫 번째. 미리보기·실험판은 뒤로."""
    def stable(ms):
        s = [m for m in ms if not re.search(r"preview|exp|experimental", m)]
        return s or ms
    for pat in (r"flash-lite", r"flash"):
        c = stable([m for m in models if re.search(pat, m) and "image" not in m and "tts" not in m and "audio" not in m])
        if c:
            return max(c, key=_version_key)
    return models[0] if models else None


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, key: str, model: str, transport=None):
        super().__init__(model)
        self._key = key
        self._transport = transport or http.request

    def translate(self, items, src_lang, glossary):
        body = {"contents": [{"role": "user", "parts": [{"text": build_prompt(items, src_lang, glossary)}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
        status, headers, raw = self._transport("POST", f"{BASE}/models/{self.model}:generateContent",
                                               _headers(self._key), json.dumps(body, ensure_ascii=False).encode("utf-8"))
        if status != 200:
            raise _error(status, raw, headers)
        try:
            d = json.loads(raw.decode("utf-8"))
        except ValueError as e:
            raise ProviderError("Gemini 답을 읽지 못했습니다") from e
        cands = d.get("candidates") or []
        if not cands:
            reason = (d.get("promptFeedback") or {}).get("blockReason", "이유 모름")
            raise ProviderError(f"Gemini 가 이 묶음을 거절했습니다({reason})")
        c = cands[0]
        if c.get("finishReason") == "MAX_TOKENS":
            raise ProviderError("Gemini 답이 길이 제한에서 잘렸습니다")
        text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if isinstance(p, dict))
        return parse_reply(text, len(items))
