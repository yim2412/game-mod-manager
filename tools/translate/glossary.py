"""공식 용어집: 게임에 들어 있는 공식 번역에서 같은 키의 (원문 언어, 한국어) 짝을 뽑는다.

원문 언어마다 따로 만든다 — 중국어 모드에 영어 용어집을 붙이면 아무 용어도 안 맞는다(처음 판이 그랬다).
짧은 것만 용어로 친다(문장은 용어집이 아니다). 같은 원문이 여러 한국어로 옮겨졌으면 가장 많이 쓴 것.
게임 업데이트를 알아채려고 원본 파일 지문을 같이 저장한다.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from core import paths, safeio, settings

from . import paradox_yml, tokens

HANGUL = re.compile(r"[가-힣]")
WORD = re.compile(r"[^\W\d_][\w'\-]*")
CJK_LANGS = frozenset({"simp_chinese", "japanese",      # 띄어쓰기가 없다 → 글자열로 찾는다
                       "zh_Hans_CN", "zh_Hant_HK", "ja_JP"})   # 문명 6 언어 코드
CJK_MIN, CJK_MAX = 2, 12                               # 용어로 칠 글자 수

# 공식 파일에 'and' → '및' 같은 짝도 있다. 번역기에 줘도 잡음뿐이라 한 단어짜리 기능어는 용어로 치지 않는다
STOPWORDS = frozenset("""a an the and or but nor of to in on at by for from with without into onto over under
is are was were be been not no yes all any none some more less most least than then this that these those it its
as if so up down out off per via vs etc ok""".split())


def _read_dir(d: Path) -> dict[str, str]:
    out = {}
    for f in sorted(d.rglob("*.yml")):
        _lang, entries, _ = paradox_yml.parse(f.read_text(encoding="utf-8-sig", errors="replace"))
        for e in entries:
            out[e.key] = e.text
    return out


def is_term(src: str, lang: str = "english", pattern=tokens.PARADOX) -> bool:
    if pattern.search(src) or "\\" in src:
        return False
    if lang in CJK_LANGS:
        s = src.strip()
        return CJK_MIN <= len(s) <= CJK_MAX and not re.search(r"[\s,.;:!?，。；：！？]", s)
    words = WORD.findall(src)
    if len(words) == 1 and (words[0].lower() in STOPWORDS or len(words[0]) < 3):
        return False
    return 0 < len(words) <= settings.GLOSSARY_MAX_WORDS and len(src) <= 40


def pairs(src: dict[str, str], ko: dict[str, str], lang: str, pattern=tokens.PARADOX) -> dict[str, str]:
    """같은 키의 (원문, 한국어)에서 용어만. 게임 공통."""
    votes: dict[str, Counter] = defaultdict(Counter)
    for k, s in src.items():
        k_ko = ko.get(k)
        if k_ko and is_term(s, lang, pattern) and HANGUL.search(k_ko) and not pattern.search(k_ko):
            votes[s.strip() if lang in CJK_LANGS else s.strip().lower()][k_ko.strip()] += 1
    return {s: c.most_common(1)[0][0] for s, c in votes.items()}


def build_paradox(loc_dir: Path, lang: str = "english") -> dict[str, str]:
    """loc_dir 아래 <lang>/ 와 korean/ 을 키로 맞춘다."""
    return pairs(_read_dir(loc_dir / lang), _read_dir(loc_dir / "korean"), lang)


def _civ6_files(game_dir: Path) -> list[Path]:
    return sorted(list((game_dir / "Base" / "Assets" / "Text").rglob("*.xml")) +
                  list(game_dir.glob("DLC/*/Text/**/*.xml")))


def build_civ6(game_dir: Path, lang: str = "en_US") -> dict[str, str]:
    """문명 6 본편·DLC 의 Text 폴더 XML 을 태그로 맞춘다(영어는 en_US/*.xml, 한국어는 Vanilla_ko_KR.xml 등)."""
    from . import civ6
    by_lang: dict[str, dict[str, str]] = {}
    for f in _civ6_files(game_dir):
        rows, _bad = civ6.parse_xml(f.read_text(encoding="utf-8-sig", errors="replace"))
        for tag, lg, txt in rows:
            by_lang.setdefault(lg, {})[tag] = txt
    return pairs(by_lang.get(lang, {}), by_lang.get("ko_KR", {}), lang, tokens.CIV6)


def load_civ6(slug: str, game_dir: Path, lang: str = "en_US") -> dict[str, str]:
    fs = _civ6_files(game_dir)
    if not fs:
        return {}
    sig = f"{len(fs)}:{max(f.stat().st_mtime_ns for f in fs)}"
    return _cached(f"{slug}_{lang}", sig, lambda: build_civ6(game_dir, lang))


def _cached(name: str, sig: str, build) -> dict[str, str]:
    cache = paths.app_home() / settings.GLOSSARY_DIR / f"{name}.json"
    try:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("signature") == sig:
            return d["terms"]
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    terms = build()
    safeio.write_text_atomic(cache, json.dumps({"signature": sig, "terms": terms}, ensure_ascii=False))
    return terms


def _signature(loc_dir: Path, lang: str) -> str:
    fs = sorted((loc_dir / "korean").rglob("*.yml")) + sorted((loc_dir / lang).rglob("*.yml"))
    return f"{len(fs)}:{max((f.stat().st_mtime_ns for f in fs), default=0)}"


def load_paradox(slug: str, loc_dir: Path, lang: str = "english") -> dict[str, str]:
    """캐시가 있고 게임 파일이 그대로면 캐시를, 아니면 새로 만든다. 공식 폴더가 없으면 빈 용어집(번역은 된다)."""
    if not (loc_dir / "korean").is_dir() or not (loc_dir / lang).is_dir():
        return {}
    cache = paths.app_home() / settings.GLOSSARY_DIR / f"{slug}_{lang}.json"
    sig = _signature(loc_dir, lang)
    try:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("signature") == sig:
            return d["terms"]
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    terms = build_paradox(loc_dir, lang)
    safeio.write_text_atomic(cache, json.dumps({"signature": sig, "terms": terms}, ensure_ascii=False))
    return terms


def pick(glossary: dict[str, str], texts: list[str], limit: int = settings.GLOSSARY_TERMS_PER_BATCH,
         lang: str = "english") -> list[tuple[str, str]]:
    """이번 묶음에 실제로 나오는 용어만. 긴 용어부터(‘Great Britain’ 이 ‘Britain’ 보다 먼저)."""
    found = set()
    if lang in CJK_LANGS:
        joined = "\n".join(tokens.PARADOX.sub(" ", t) for t in texts)
        found = {t for t in glossary if t in joined}
        order = sorted(found, key=lambda s: (-len(s), s))
    else:
        for t in texts:
            words = [w.lower() for w in WORD.findall(tokens.PARADOX.sub(" ", t))]
            for n in range(settings.GLOSSARY_MAX_WORDS, 0, -1):
                for i in range(len(words) - n + 1):
                    ph = " ".join(words[i:i + n])
                    if ph in glossary:
                        found.add(ph)
        order = sorted(found, key=lambda s: (-len(s.split()), s))
    return [(s, glossary[s]) for s in order][:limit]
