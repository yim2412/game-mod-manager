"""새 버전 확인: 켤 때 GitHub 최신 릴리스 번호를 읽어 지금 판보다 새로우면 알린다(2026-11-29, 나중에 표의 조건 충족:
릴리스를 세 번 냈는데 0.1.0 을 받은 사람은 새 판을 알 길이 없다).

- 배포는 zip 뿐이라 자동 설치는 하지 않는다. 릴리스 페이지를 연다(피파 updatecheck 의 포터블 경로와 같다).
- 하루 한 번만 묻는다(update.json). 같은 날 다시 켜면 그 결과를 쓴다.
- 실패(오프라인·한도·릴리스 없음·이상한 응답)는 UNKNOWN 으로 조용히. 확인 못 했는데 "최신"이라고 하지 않는다.
- 보내는 것: 공개 API 주소와 앱 이름 User-Agent 뿐. 개인정보는 넣지 않는다.
"""

from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

import model  # noqa: F401  (tools 경로)
from core import paths, safeio, settings
from version import LATEST_API, RELEASES_URL, VERSION

USER_AGENT = "game-mod-manager"
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
NEWER, LATEST, UNKNOWN = "newer", "latest", "unknown"


@dataclass(frozen=True)
class Result:
    status: str
    tag: str = ""
    url: str = RELEASES_URL


def parse_version(tag: str) -> tuple[int, int, int] | None:
    m = _VERSION.match((tag or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def is_newer(tag: str, current: str) -> bool:
    a, b = parse_version(tag), parse_version(current)
    return a is not None and b is not None and a > b


def fetch(url: str = LATEST_API) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=settings.UPDATE_TIMEOUT_S) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, b""
        finally:
            e.close()


def interpret(status: int, body: bytes, current: str = VERSION) -> Result:
    if status != 200:                 # 404 = 릴리스가 없다, 403/429 = 한도
        return Result(UNKNOWN)
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return Result(UNKNOWN)
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return Result(UNKNOWN)
    tag = str(data.get("tag_name") or "")
    if parse_version(tag) is None or parse_version(current) is None:
        return Result(UNKNOWN)
    url = data.get("html_url") if isinstance(data.get("html_url"), str) else RELEASES_URL
    if not url.startswith("https://github.com/"):
        url = RELEASES_URL            # 받은 주소를 그대로 열지 않는다(우리 저장소 페이지만)
    return Result(NEWER if is_newer(tag, current) else LATEST, tag, url)


def _cache_path():
    return paths.app_home() / settings.UPDATE_FILE


def _load_cache() -> dict:
    try:
        d = json.loads(_cache_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def check(current: str = VERSION, *, force: bool = False, fetcher=fetch, now=time.time) -> Result:
    """하루 한 번만 묻는다. force 면(도움말 → 새 버전 확인) 바로 묻는다. 예외를 밖으로 내지 않는다."""
    cache = _load_cache()
    fresh = isinstance(cache.get("checked"), (int, float)) and now() - cache["checked"] < settings.UPDATE_EVERY_S
    if fresh and not force and cache.get("current") == current:
        tag = str(cache.get("tag") or "")
        if parse_version(tag):
            return Result(NEWER if is_newer(tag, current) else LATEST, tag, str(cache.get("url") or RELEASES_URL))
        return Result(UNKNOWN)
    try:
        r = interpret(*fetcher(), current=current)
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError, ValueError):
        r = Result(UNKNOWN)
    try:
        safeio.write_text_atomic(_cache_path(), json.dumps(
            {"checked": now(), "current": current, "tag": r.tag, "url": r.url}, ensure_ascii=False))
    except OSError:
        pass                          # 기록을 못 남겨도 알림은 보여 준다(다음에 한 번 더 묻을 뿐)
    return r
