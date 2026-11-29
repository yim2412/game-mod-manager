"""번역 기억: 문구마다 원문 지문·번역·상태. 바뀐 문구만 다시 번역하고, 중간에 끊겨도 이어서 한다.

%APPDATA%\\게임관리\\translations\\<게임>\\<모드>.json. 요청 한 묶음이 끝날 때마다 저장한다(원자적 쓰기).
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from core import paths, safeio, settings

OK, FAILED = "ok", "failed"


def fingerprint(src: str) -> str:
    return hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]


def memory_path(slug: str, mod_key: str) -> Path:
    return paths.app_home() / settings.TRANSLATIONS_DIR / slug / f"{mod_key}.json"


class Memory:
    def __init__(self, slug: str, mod_key: str):
        self.path = memory_path(slug, mod_key)
        self.data = {"version": 1, "entries": {}}
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(d, dict) and isinstance(d.get("entries"), dict):
                    self.data = d
            except (OSError, ValueError):
                # 깨진 기억은 버리고 새로 — 원문은 모드에 있으니 다시 번역하면 된다. 깨진 파일은 옆에 남겨 둔다
                self.path.replace(self.path.with_suffix(".broken.json"))

    @property
    def entries(self) -> dict:
        return self.data["entries"]

    def done(self, key: str, src: str) -> str | None:
        """원문이 그대로이고 번역이 성공했으면 번역을, 아니면 None."""
        e = self.entries.get(key)
        if e and e.get("status") == OK and e.get("src_hash") == fingerprint(src):
            return e.get("ko")
        return None

    def put(self, key: str, src: str, ko: str, provider: str, model: str) -> None:
        self.entries[key] = {"src_hash": fingerprint(src), "src": src, "ko": ko, "status": OK,
                             "provider": provider, "model": model, "at": time.strftime("%Y-%m-%d %H:%M:%S")}

    def fail(self, key: str, src: str, reason: str) -> None:
        self.entries[key] = {"src_hash": fingerprint(src), "src": src, "status": FAILED, "reason": reason,
                             "at": time.strftime("%Y-%m-%d %H:%M:%S")}

    def failed(self) -> dict[str, str]:
        return {k: e.get("reason", "") for k, e in self.entries.items() if e.get("status") == FAILED}

    def save(self) -> None:
        safeio.write_text_atomic(self.path, json.dumps(self.data, ensure_ascii=False, indent=1))
