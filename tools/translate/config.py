"""번역 설정: 어느 서비스·어느 모델·키(암호문). %APPDATA%\\게임관리\\translate.json.

키는 DPAPI 암호문으로만 저장한다(core.secret). 저장소·배포판·기록 어디에도 평문 키가 없다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from core import paths, safeio, secret

CONFIG_FILE = "translate.json"
PROVIDERS = {"gemini": "Gemini (Google)"}   # OpenAI·Claude 는 붙일 때 한 줄씩


@dataclass
class Config:
    provider: str = "gemini"
    model: str = ""
    key_enc: str = ""

    @property
    def has_key(self) -> bool:
        return bool(self.key_enc)


def _path():
    return paths.app_home() / CONFIG_FILE


def load() -> Config:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return Config(provider=str(d.get("provider", "gemini")), model=str(d.get("model", "")),
                      key_enc=str(d.get("key_enc", "")))
    except (OSError, ValueError, AttributeError):
        return Config()


def save(cfg: Config) -> None:
    safeio.write_text_atomic(_path(), json.dumps({"provider": cfg.provider, "model": cfg.model, "key_enc": cfg.key_enc},
                                                 ensure_ascii=False, indent=1))


def set_key(cfg: Config, key: str) -> Config:
    cfg.key_enc = secret.protect(key.strip()) if key.strip() else ""
    return cfg


def key_of(cfg: Config) -> str:
    if not cfg.key_enc:
        raise secret.SecretError("번역 키가 없습니다. 설정에서 키를 넣어 주세요")
    return secret.unprotect(cfg.key_enc)


def make_provider(cfg: Config, transport=None):
    from .gemini import GeminiProvider
    if cfg.provider == "gemini":
        if not cfg.model:
            raise secret.SecretError("모델이 정해지지 않았습니다. 설정에서 [연결 확인]을 눌러 주세요")
        return GeminiProvider(key_of(cfg), cfg.model, transport)
    raise ValueError(f"모르는 번역 서비스: {cfg.provider}")
