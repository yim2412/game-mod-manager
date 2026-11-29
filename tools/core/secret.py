"""비밀(번역 키)을 Windows 사용자 계정으로 암호화한다(DPAPI). 같은 PC·같은 계정에서만 풀린다.

파일에는 암호문만 남는다. 기록·오류 문구·로그에 키를 넣지 않는다 — mask() 로 끝 4자만.
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes

_crypt32 = ctypes.windll.crypt32
_kernel32 = ctypes.windll.kernel32
ENTROPY = b"gamemgr-translate-key-v1"   # 다른 프로그램이 같은 계정 DPAPI 로 만든 값과 섞이지 않게


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    b = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    b._keep = buf   # 버퍼가 먼저 사라지지 않게
    return b


def _take(b: _Blob) -> bytes:
    try:
        return ctypes.string_at(b.pbData, b.cbData)
    finally:
        _kernel32.LocalFree(b.pbData)


class SecretError(RuntimeError):
    pass


def protect(text: str) -> str:
    out = _Blob()
    if not _crypt32.CryptProtectData(ctypes.byref(_blob(text.encode("utf-8"))), None, ctypes.byref(_blob(ENTROPY)),
                                     None, None, 0x1, ctypes.byref(out)):   # CRYPTPROTECT_UI_FORBIDDEN
        raise SecretError("키를 암호화하지 못했습니다")
    return base64.b64encode(_take(out)).decode("ascii")


def unprotect(token: str) -> str:
    out = _Blob()
    try:
        raw = base64.b64decode(token.encode("ascii"), validate=True)
    except ValueError as e:
        raise SecretError("저장된 키가 깨졌습니다. 키를 다시 넣어 주세요") from e
    if not _crypt32.CryptUnprotectData(ctypes.byref(_blob(raw)), None, ctypes.byref(_blob(ENTROPY)),
                                       None, None, 0x1, ctypes.byref(out)):
        raise SecretError("저장된 키를 풀 수 없습니다(다른 PC·다른 Windows 계정에서 저장한 키). 키를 다시 넣어 주세요")
    return _take(out).decode("utf-8")


def mask(key: str) -> str:
    return "…" + key[-4:] if len(key) > 8 else "…"
