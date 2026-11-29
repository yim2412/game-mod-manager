"""문명 6 모드의 문구 읽기와 번역 모드 쓰기.

실측(창작마당 153개, 2026-11-29):
- XML: <LocalizedText> 191 · <BaseGameText> 42 · <EnglishText> 18 파일. 줄은 <Row>/<Replace>, 값은 속성(Tag=, Language=, Text=)
  이거나 자식 요소(<Text>…</Text>). BaseGameText·EnglishText 는 언어가 없으면 en_US.
- SQL: INSERT INTO LocalizedText (Language, Tag, Text) VALUES (…), (…); 64 파일. 문자열 안 따옴표는 ''.
- 창작마당 항목 하나에 모드(.modinfo)가 여럿일 수 있다 → 폴더 전체가 아니라 그 modinfo 가 부르는 파일만 읽는다.
번역 모드: <문서>\\My Games\\Sid Meier's Civilization VI\\Mods\\gamemgr_ko_<원본 ModId>\\ (.modinfo + Text/ko_KR.xml).
게임 언어가 한국어일 때 ko_KR 줄이 보인다(없는 키는 en_US 로 떨어진다).
"""

from __future__ import annotations

import re
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from core import journal, safeio

from . import paradox_yml, tokens
from .victoria3 import ModText, is_korean

PREFIX = "gamemgr_ko_"
TOKENS = tokens.CIV6
KO = "ko_KR"
TEXT_TABLES = {"LocalizedText", "BaseGameText", "EnglishText", "FrontEndText"}
ID_NS = uuid.UUID("6f1c2b7e-3a4d-4e5f-8a9b-0c1d2e3f4a5b")   # 번역 모드 ModId 를 원본 ModId 에서 늘 같게 만든다


def _child(el, name):
    c = el.find(name)
    return c.text if c is not None else None


BARE_AMP = re.compile(r"&(?!(?:[A-Za-z]+|#\d+|#x[0-9A-Fa-f]+);)")
ROW_RE = re.compile(r"<(Row|Replace)\b([^>]*?)(?:/>|>(.*?)</\1\s*>)", re.S)
ATTR_RE = re.compile(r'(\w+)\s*=\s*"([^"]*)"')


def _unescape(s: str) -> str:
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'")
            .replace("&amp;", "&"))


def _rows_loose(text: str) -> list[tuple[str, str, str]]:
    """형식이 깨진 문구 파일용: 줄 단위로 골라 읽는다(게임은 이런 파일도 읽는 것으로 보인다)."""
    out = []
    for _kind, attrs, body in ROW_RE.findall(text):
        a = dict(ATTR_RE.findall(attrs))
        inner = {k: v for k, v in re.findall(r"<(Tag|Language|Text)>(.*?)</\1>", body or "", re.S)}
        tag = a.get("Tag") or inner.get("Tag")
        txt = a.get("Text") if "Text" in a else inner.get("Text")
        if tag and txt is not None:
            out.append((_unescape(tag.strip()), (a.get("Language") or inner.get("Language") or "en_US").strip(), _unescape(txt)))
    return out


def has_text_table(text: str) -> bool:
    return any(f"<{t}" in text for t in TEXT_TABLES)


def parse_xml(text: str) -> tuple[list[tuple[str, str, str]], int]:
    """(태그, 언어, 문구) 목록과 못 읽은 문구 파일 수(0/1).

    실측: 문구 파일 중에도 'Bee&Bloom' 같은 맨 & · 어긋난 닫는 태그가 있었다. 맨 & 를 고쳐 다시 읽고,
    그래도 안 되면 줄 단위로 골라 읽는다. 문구 표가 없는 파일(화면 배치·아이콘)은 실패로 치지 않는다.
    """
    text = text.lstrip("﻿")
    root = None
    for attempt in (text, BARE_AMP.sub("&amp;", text)):
        try:
            root = ET.fromstring(attempt)
            break
        except ET.ParseError:
            continue
    if root is None:
        if not has_text_table(text):
            return [], 0
        rows = _rows_loose(text)
        return rows, 0 if rows else 1
    out = []
    for table in root.iter():
        if table.tag not in TEXT_TABLES:
            continue
        default_lang = "en_US"
        for row in table:
            if row.tag not in ("Row", "Replace"):
                continue
            tag = row.get("Tag") or _child(row, "Tag")
            lang = row.get("Language") or _child(row, "Language") or default_lang
            txt = row.get("Text")
            if txt is None:
                txt = _child(row, "Text")
            if tag and txt is not None:
                out.append((tag.strip(), lang.strip(), txt))
    return out, 0


_INSERT = re.compile(r"INSERT\s+(?:OR\s+\w+\s+)?INTO\s+LocalizedText\s*\(([^)]*)\)\s*VALUES\s*(.*?);", re.I | re.S)


def _sql_values(s: str) -> list[list[str | None]]:
    """VALUES 뒤 (…), (…) 를 값 목록으로. 문자열은 '…' 이고 안의 따옴표는 ''."""
    rows, cur, i, n = [], None, 0, len(s)
    while i < n:
        c = s[i]
        if c == "(":
            cur = []
            i += 1
        elif c == ")":
            if cur is not None:
                rows.append(cur)
            cur = None
            i += 1
        elif c == "'":
            j, buf = i + 1, []
            while j < n:
                if s[j] == "'" and j + 1 < n and s[j + 1] == "'":
                    buf.append("'")
                    j += 2
                elif s[j] == "'":
                    break
                else:
                    buf.append(s[j])
                    j += 1
            if cur is not None:
                cur.append("".join(buf))
            i = j + 1
        elif cur is not None and s[i:i + 4].upper() == "NULL":
            cur.append(None)
            i += 4
        else:
            i += 1   # 쉼표·공백·숫자(문구 표에는 없다)
    return rows


def parse_sql(text: str) -> list[tuple[str, str, str]]:
    out = []
    for cols, values in _INSERT.findall(text):
        names = [c.strip().strip('"`[]').lower() for c in cols.split(",")]
        if not {"tag", "text"} <= set(names):
            continue
        for row in _sql_values(values):
            if len(row) != len(names):
                continue
            d = dict(zip(names, row))
            if d.get("tag") and d.get("text") is not None:
                out.append((d["tag"], d.get("language") or "en_US", d["text"]))
    return out


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def modinfo(path: Path) -> tuple[str, str | None, list[Path]]:
    """(ModId, 이름, 문구가 있을 수 있는 파일들). 액션이 부르는 .xml/.sql — 없으면 Files 목록."""
    root = ET.fromstring(_read(path).lstrip("﻿"))
    mod_id = root.get("id") or path.stem
    name = None
    props = root.find("Properties")
    if props is not None:
        name = _child(props, "Name")
    files = []
    for sect in ("FrontEndActions", "InGameActions"):
        s = root.find(sect)
        if s is not None:
            files += [f.text for f in s.iter("File") if f.text]
    if not files:
        fs = root.find("Files")
        files = [f.text for f in (fs.iter("File") if fs is not None else []) if f.text]
    base = path.parent
    out = []
    for f in dict.fromkeys(files):
        p = (base / f.replace("\\", "/")).resolve()
        if p.suffix.lower() in (".xml", ".sql") and p.is_file():
            out.append(p)
    return mod_id, name, out


def read_mod(modinfo_path: Path, title: str | None = None) -> ModText:
    mod_id, name, files = modinfo(Path(modinfo_path))
    by_lang: dict[str, dict[str, str]] = {}
    skipped = 0
    for f in files:
        if f.suffix.lower() == ".sql":
            rows = parse_sql(_read(f))
        else:
            rows, bad = parse_xml(_read(f))
            skipped += bad
        for tag, lang, txt in rows:
            by_lang.setdefault(lang, {})[tag] = txt
    done = {t for t, x in by_lang.get(KO, {}).items() if is_korean(x, TOKENS)}
    others = {l: d for l, d in by_lang.items() if l != KO}
    src = "en_US" if "en_US" in others else (max(others, key=lambda l: len(others[l])) if others else None)
    entries = {t: paradox_yml.Entry(t, "", x) for t, x in (others.get(src) or {}).items()}
    return ModText(mod_key=mod_id, title=title or name or Path(modinfo_path).stem, src_lang=src, entries=entries,
                   korean_done=done, skipped_lines=skipped)


def korean_keys(modinfo_path: Path) -> set[str]:
    """이 모드가 진짜 한국어(ko_KR)로 주는 태그 — 한국어 번역 모드가 남의 문구를 번역해 주는 경우를 찾으려고."""
    return set(read_mod(Path(modinfo_path)).korean_done)


def to_translate(mt: ModText) -> dict:
    return {k: e for k, e in mt.entries.items() if k not in mt.korean_done}


def _safe(mod_key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", mod_key)


def mod_dir_for(mods_root: Path, mod_key: str) -> Path:
    return Path(mods_root) / f"{PREFIX}{_safe(mod_key)}"


def translation_mod_id(mod_key: str) -> str:
    return str(uuid.uuid5(ID_NS, "gamemgr.ko." + mod_key))


def write_translation_mod(mt: ModText, translated: dict[str, str], mods_root: Path) -> Path | None:
    keys = [k for k in mt.entries if k in translated]
    if not keys:
        return None
    out = mod_dir_for(mods_root, mt.mod_key)
    rows = "\n".join(f'    <Replace Tag={quoteattr(k)} Language="{KO}">\n      <Text>{escape(translated[k])}</Text>\n    </Replace>'
                     for k in keys)
    xml = f'<?xml version="1.0" encoding="utf-8"?>\n<GameData>\n  <LocalizedText>\n{rows}\n  </LocalizedText>\n</GameData>\n'
    title = escape(f"[한국어] {mt.title}")
    action = ('<UpdateText id="GameMgrKo"><Properties><LoadOrder>10000</LoadOrder></Properties>'
              '<File>Text/ko_KR.xml</File></UpdateText>')   # 원본보다 늦게 — 같은 키를 덮는다
    info = (f'<?xml version="1.0" encoding="utf-8"?>\n<Mod id="{translation_mod_id(mt.mod_key)}" version="1">\n'
            f"  <Properties>\n    <Name>{title}</Name>\n"
            f"    <Description>{escape(mt.title)} 의 한국어 번역(게임관리가 만든 개인용 번역 모드, 배포 금지)</Description>\n"
            f"    <Authors>게임관리</Authors>\n    <AffectsSavedGames>0</AffectsSavedGames>\n  </Properties>\n"
            f"  <FrontEndActions>{action}</FrontEndActions>\n  <InGameActions>{action}</InGameActions>\n"
            f"  <Files><File>Text/ko_KR.xml</File></Files>\n</Mod>\n")
    safeio.write_text_atomic(out / "Text" / "ko_KR.xml", xml)
    safeio.write_text_atomic(out / f"{PREFIX}{_safe(mt.mod_key)}.modinfo", info)
    journal.record("translate_write", "civ6", mod=mt.mod_key, title=mt.title, dir=out, keys=len(keys))
    return out
