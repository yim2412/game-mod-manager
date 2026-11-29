"""게임 그림: Steam 라이브러리 캐시(appcache\\librarycache\\<appid>\\…)의 library_hero.jpg·logo.png 로 배너를 꾸미고,
그림에서 강조색을 뽑는다(2026-11-30 사용자: 게임과 관련된 테마로).

- 그림은 각자 PC 의 Steam 폴더에서 읽기만 한다. 프로그램·저장소에 넣지 않는다(게임사 그림이라).
- 처음엔 게임마다 색을 손으로 골랐는데(빅토리아 3 진홍·림월드 연두) 게임 화면과 관련이 없었다 → 그림에서 뽑는다.
  실측(그림에서 뽑은 원래 색): 문명 6 금빛 f0d090 · 빅토리아 3 갈색 907050 · 림월드 청록 107050.
- 그림이 없으면(캐시를 지웠거나 Steam 게임이 아님) None — 화면은 손으로 고른 색 테마로 돌아간다.
- 문명 6 로고는 글자가 어두워 어두운 배너에 묻혔다(시안) → 로고가 어두우면 밝은 색으로 바꿔 그린다.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QColor, QImage

import model  # noqa: F401  (tools 경로)
from core import paths
import theme

HERO = "library_hero.jpg"
LOGO = "logo.png"
SAMPLE = (80, 40)          # 색을 뽑을 때 줄이는 크기(빠르게)
BUCKET = 32                # 색을 이 단위로 묶어 센다
VIVID_SAT, VIVID_VAL = 90, 110       # 강조색 후보(0~255): 이보다 칙칙하거나 어두우면 뺀다
LIGHT_RANGE = (0.42, 0.66)           # 강조색 밝기(HSL) — 어두운 배경 위에서 읽히고, 위 글자도 읽히게
SAT_MIN = 0.35
DARK_LOGO = 0.35           # 로고 평균 밝기가 이보다 낮으면 밝게 바꿔 그린다
LOGO_LIGHT = theme.TEXT
LOGO_MAX = (440, 160)      # 로고를 이 안으로 줄여 둔다(배너 높이에 맞춰 그릴 때 다시 줄인다)
BANNER_H = 112             # 그림이 있을 때 배너 높이


@dataclass(frozen=True)
class Art:
    hero: QImage
    logo: QImage | None
    accent: str


def cache_root(steam: Path | None = None) -> Path | None:
    steam = steam if steam is not None else paths.steam_path()
    return steam / "appcache" / "librarycache" if steam else None


def _biggest(folder: Path, name: str) -> Path | None:
    try:
        hits = [p for p in folder.rglob(name) if p.is_file()]
    except OSError:
        return None
    return max(hits, key=lambda p: p.stat().st_size) if hits else None


def accent_of(img: QImage) -> str:
    """그림에서 많이 나오는 선명한 색 → 글자가 읽히는 밝기로 맞춘 강조색."""
    small = img.scaled(*SAMPLE)
    cnt: Counter = Counter()
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            cnt[(c.red() // BUCKET * BUCKET + BUCKET // 2, c.green() // BUCKET * BUCKET + BUCKET // 2,
                 c.blue() // BUCKET * BUCKET + BUCKET // 2)] += 1
    common = [QColor(*k) for k, _ in cnt.most_common(40)]
    vivid = [c for c in common if c.hsvSaturation() > VIVID_SAT and c.value() > VIVID_VAL]
    c = vivid[0] if vivid else (common[0] if common else QColor(theme.ACCENT))
    h, s, light = c.hslHueF(), c.hslSaturationF(), c.lightnessF()
    light = min(max(light, LIGHT_RANGE[0]), LIGHT_RANGE[1])
    return QColor.fromHslF(max(h, 0.0), max(s, SAT_MIN), light).name()


def _brightness(img: QImage) -> float:
    small = img.scaled(64, 32)
    tot = n = 0.0
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            if c.alpha() > 128:
                tot += c.lightnessF()
                n += 1
    return tot / n if n else 1.0


def readable_logo(img: QImage) -> QImage:
    """어두운 로고는 밝은 색으로(모양은 그대로, 투명도 유지)."""
    if _brightness(img) >= DARK_LOGO:
        return img
    out = img.convertToFormat(QImage.Format.Format_ARGB32)
    light = QColor(LOGO_LIGHT)
    for y in range(out.height()):
        for x in range(out.width()):
            a = out.pixelColor(x, y).alpha()
            if a:
                out.setPixelColor(x, y, QColor(light.red(), light.green(), light.blue(), a))
    return out


@lru_cache(maxsize=16)
def load(appid: str, root: str | None = None) -> Art | None:
    """그 게임의 그림과 강조색. 없으면 None. 같은 게임은 한 번만 읽는다(게임을 오갈 때 다시 읽지 않게)."""
    base = Path(root) if root else cache_root()
    if base is None or not (base / str(appid)).is_dir():
        return None
    hero_p = _biggest(base / str(appid), HERO)
    if hero_p is None:
        return None
    hero = QImage(str(hero_p))
    if hero.isNull():
        return None
    logo_p = _biggest(base / str(appid), LOGO)
    logo = QImage(str(logo_p)) if logo_p else None
    if logo is not None and logo.isNull():
        logo = None
    if logo is not None:   # 배너에 쓸 크기로 먼저 줄인다 — 원본(수십만 점)을 점마다 바꾸면 느리다
        from PySide6.QtCore import Qt
        logo = logo.scaled(*LOGO_MAX, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return Art(hero, readable_logo(logo) if logo is not None else None, accent_of(hero))
