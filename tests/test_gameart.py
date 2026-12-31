"""게임 그림: 가짜 Steam 캐시 폴더에 테스트가 만든 그림을 두고 — 찾기·색 뽑기·어두운 로고 밝히기·없을 때. 진짜 그림은 안 읽는다."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))

try:
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None

if QApplication is not None:
    import gameart  # noqa: E402
    import theme  # noqa: E402
from test_core import Tmp  # noqa: E402


def img(w, h, fill, half=None, alpha=False):
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor(0, 0, 0, 0) if alpha else QColor(fill))
    if alpha:
        for y in range(h // 4, h * 3 // 4):
            for x in range(w // 4, w * 3 // 4):
                im.setPixelColor(x, y, QColor(fill))
    if half:
        for y in range(h):
            for x in range(w // 2):
                im.setPixelColor(x, y, QColor(half))
    return im


@unittest.skipIf(QApplication is None, "PySide6 없음")
class ArtTest(Tmp):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        gameart.load.cache_clear()
        self.cache = self.root / "librarycache"

    def put(self, appid, hero=None, logo=None, sub="h1"):
        d = self.cache / appid / sub
        d.mkdir(parents=True, exist_ok=True)
        if hero is not None:
            hero.save(str(d / gameart.HERO), "JPG")
        if logo is not None:
            logo.save(str(self.cache / appid / gameart.LOGO), "PNG")

    def test_accent_from_vivid_part_and_readable(self):
        # 그림 대부분이 칙칙한 회색이어도 선명한 쪽(빨강)을 강조색으로 — 그리고 밝기를 읽히는 범위로
        a = QColor(gameart.accent_of(img(200, 100, "#555555", half="#c81e1e")))
        self.assertLess(abs(a.hslHue() - 0), 15)
        self.assertTrue(gameart.LIGHT_RANGE[0] - 0.01 <= a.lightnessF() <= gameart.LIGHT_RANGE[1] + 0.01)
        dark = QColor(gameart.accent_of(img(100, 50, "#081830")))                 # 아주 어두운 그림 → 밝혀서
        self.assertGreaterEqual(dark.lightnessF(), gameart.LIGHT_RANGE[0] - 0.01)
        light = QColor(gameart.accent_of(img(100, 50, "#f6f0d0")))                # 아주 밝은 그림 → 눌러서
        self.assertLessEqual(light.lightnessF(), gameart.LIGHT_RANGE[1] + 0.01)

    def test_dark_logo_is_brightened_light_logo_kept(self):
        dark = img(80, 40, "#202020", alpha=True)
        out = gameart.readable_logo(dark)
        c = out.pixelColor(40, 20)
        self.assertEqual(c.name(), QColor(theme.TEXT).name())                     # 밝은 글자로
        self.assertEqual(out.pixelColor(1, 1).alpha(), 0)                         # 투명한 곳은 그대로
        light = img(80, 40, "#f0f0f0", alpha=True)
        self.assertIs(gameart.readable_logo(light), light)

    def test_load_finds_biggest_and_missing_is_none(self):
        self.put("111", hero=img(300, 100, "#2050c0"), logo=img(600, 200, "#ffffff", alpha=True))
        self.put("111", hero=img(30, 10, "#c02020"), sub="h2")                     # 더 작은 다른 그림
        art = gameart.load("111", str(self.cache))
        self.assertEqual(art.hero.width(), 300)                                   # 큰 쪽(진짜 배너 그림)
        self.assertLessEqual(art.logo.width(), gameart.LOGO_MAX[0])               # 로고는 줄여 둔다
        self.assertLess(abs(QColor(art.accent).hslHue() - 220), 15)
        self.assertIsNone(gameart.load("999", str(self.cache)))                   # 캐시에 없는 게임
        self.put("222", logo=img(50, 20, "#ffffff", alpha=True))
        self.assertIsNone(gameart.load("222", str(self.cache)))                   # 배너 그림이 없으면
        (self.cache / "333" / "x").mkdir(parents=True)
        (self.cache / "333" / "x" / gameart.HERO).write_bytes(b"not an image")
        self.assertIsNone(gameart.load("333", str(self.cache)))                   # 깨진 그림
        self.put("444", hero=img(100, 50, "#20a040"))
        self.assertIsNone(gameart.load("444", str(self.cache)).logo)              # 로고 없어도 배너는 된다
        self.assertIsNone(gameart.load("111", str(self.root / "없음")))

    def test_palette_uses_art_accent(self):
        p = theme.palette("civ6", "#30a0a0")
        self.assertEqual(p["accent"], "#30a0a0")
        self.assertNotEqual(theme.palette("civ6")["accent"], "#30a0a0")


if __name__ == "__main__":
    unittest.main()
