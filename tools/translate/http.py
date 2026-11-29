"""번역기들이 쓰는 HTTP 한 곳. 표준 라이브러리 urllib 만 — exe 에 새 패키지를 넣지 않는다.

request(method, url, headers, body) -> (상태 코드, 헤더 dict, 본문 bytes). 테스트는 이 함수를 가짜로 바꿔 끼운다.
네트워크 오류(연결 실패·시간 초과)는 ProviderError 로 — 엔진이 다시 시도한다.
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.request

from core import settings

from .providers import ProviderError

USER_AGENT = "game-mod-manager"   # 연락처·개인정보를 넣지 않는다


def request(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers={**headers, "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=settings.TRANSLATE_TIMEOUT_S) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        # 오류 응답도 연결을 닫는다 — 안 닫으면 한도(429)를 자주 맞는 긴 번역에서 연결이 쌓인다
        try:
            return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read() or b""
        finally:
            e.close()
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
        # 주소에 키가 들어가지 않으므로(헤더로 보낸다) 그대로 보여 줘도 된다. 그래도 이유만
        raise ProviderError(f"번역 서비스에 연결하지 못했습니다(인터넷 연결을 확인해 주세요): {getattr(e, 'reason', e)}") from e
