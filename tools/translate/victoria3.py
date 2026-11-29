"""빅토리아 3 모드의 문구 읽기와 번역 모드 쓰기.

- 원문: localization/<언어>/**/*_l_<언어>.yml. 영어가 있으면 영어, 없으면 문구가 가장 많은 다른 언어(중국어 모드 등).
  replace/ 아래 파일이 같은 키를 덮는다(게임과 같은 순서로 읽는다).
- 이미 한국어인 키는 건너뛴다. "한국어 파일" 이어도 내용이 영어인 경우가 많아(실측 20개 중 9개) 한글 비율로 판단한다.
- 번역 모드: <문서>\\Paradox Interactive\\Victoria 3\\mod\\gamemgr_ko_<id>\\
    .metadata/metadata.json
    localization/korean/replace/gamemgr_ko_<id>_l_korean.yml   (replace: 원본의 같은 키를 확실히 덮는다)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from core import journal, safeio, settings

from . import paradox_yml, tokens

HANGUL = re.compile(r"[가-힣]")
LETTER = re.compile(r"[^\W\d_]")
PREFIX = "gamemgr_ko_"
SOURCE_ORDER = ["english"]   # 그다음은 문구가 많은 언어 순


@dataclass
class ModText:
    mod_key: str                       # 창작마당 번호 또는 폴더 이름
    title: str
    src_lang: str | None
    entries: dict[str, paradox_yml.Entry] = field(default_factory=dict)   # 번역할 원문(키 → 항목)
    korean_done: set[str] = field(default_factory=set)                    # 원본에 이미 진짜 한국어가 있는 키
    skipped_lines: int = 0
    supported_version: str = ""


def is_korean(text: str, pattern=tokens.PARADOX) -> bool:
    # 기호를 빼고 센다 — '[ICON_Gold] 금 획득' 은 기호 속 영문자까지 세면 한글 비율이 30% 아래라 한국어가 아닌 것으로 봤다
    body = pattern.sub(" ", text)
    letters = LETTER.findall(body)
    return bool(letters) and len(HANGUL.findall(body)) / len(letters) >= settings.HANGUL_MIN_RATIO


def _files_by_lang(mod_dir: Path) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    loc = mod_dir / "localization"
    if not loc.is_dir():
        return out
    for f in loc.rglob("*.yml"):
        lang = paradox_yml.file_lang(f.name)
        if lang:
            out.setdefault(lang, []).append(f)
    for fs in out.values():
        # replace/ 가 나중(덮어쓰기), 그 안에서는 이름순 — 게임이 읽는 순서와 같게
        fs.sort(key=lambda p: ("replace" in [x.lower() for x in p.parts], str(p).lower()))
    return out


def _read(files: list[Path]) -> tuple[dict[str, paradox_yml.Entry], int]:
    out, skipped = {}, 0
    for f in files:
        _l, es, sk = paradox_yml.parse(f.read_text(encoding="utf-8-sig", errors="replace"))
        skipped += sk
        for e in es:
            out[e.key] = e
    return out, skipped


def read_mod(mod_dir: Path, title: str | None = None) -> ModText:
    mod_dir = Path(mod_dir)
    meta = {}
    try:
        meta = json.loads((mod_dir / ".metadata" / "metadata.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    by_lang = _files_by_lang(mod_dir)
    korean, _ = _read(by_lang.get("korean", []))
    done = {k for k, e in korean.items() if is_korean(e.text)}
    others = {lang: fs for lang, fs in by_lang.items() if lang != "korean"}
    src = next((l for l in SOURCE_ORDER if l in others), None)
    read_cache = {}
    if src is None and others:
        for lang, fs in others.items():
            read_cache[lang] = _read(fs)
        src = max(read_cache, key=lambda l: len(read_cache[l][0]))
    entries, skipped = read_cache.get(src) or (_read(others[src]) if src else ({}, 0))
    return ModText(mod_key=mod_dir.name, title=title or meta.get("name") or mod_dir.name, src_lang=src,
                   entries=entries, korean_done=done, skipped_lines=skipped,
                   supported_version=str(meta.get("supported_game_version", "")))


def korean_keys(mod_dir: Path) -> set[str]:
    """이 모드가 진짜 한국어로 주는 키(창작마당 한국어 번역 모드가 남의 키를 번역해 주는 경우를 찾으려고)."""
    korean, _ = _read(_files_by_lang(Path(mod_dir)).get("korean", []))
    return {k for k, e in korean.items() if is_korean(e.text)}


def to_translate(mt: ModText) -> dict[str, paradox_yml.Entry]:
    return {k: e for k, e in mt.entries.items() if k not in mt.korean_done}


def mod_dir_for(mods_root: Path, mod_key: str) -> Path:
    return Path(mods_root) / f"{PREFIX}{mod_key}"


def write_translation_mod(mt: ModText, translated: dict[str, str], mods_root: Path) -> Path | None:
    """번역된 키만 담은 번역 모드를 쓴다(없으면 None). 번역 못 한 키는 빠져서 원문이 보인다."""
    keys = [k for k in mt.entries if k in translated]
    if not keys:
        return None
    out = mod_dir_for(mods_root, mt.mod_key)
    meta = {"name": f"[한국어] {mt.title}", "id": f"gamemgr.ko.{mt.mod_key}", "version": "1",
            "supported_game_version": mt.supported_version,
            "short_description": f"{mt.title} 의 한국어 번역(게임관리가 만든 개인용 번역 모드, 배포 금지)",
            "tags": ["Translation"], "relationships": [], "game_custom_data": {"multiplayer_synchronized": False}}
    safeio.write_text_atomic(out / ".metadata" / "metadata.json", json.dumps(meta, ensure_ascii=False, indent=2))
    entries = [paradox_yml.Entry(k, mt.entries[k].version, translated[k]) for k in keys]
    yml = out / "localization" / "korean" / "replace" / f"{PREFIX}{mt.mod_key}_l_korean.yml"
    safeio.write_text_atomic(yml, paradox_yml.dump("korean", entries))
    journal.record("translate_write", "victoria3", mod=mt.mod_key, title=mt.title, dir=out, keys=len(keys))
    return out
