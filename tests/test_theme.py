"""테마 규칙: 색 숫자는 theme.py 에만 · QSS 에 글꼴 지정 금지 · 그림 파일이 있고 빌드에 들어간다."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "apps" / "gamemgr"
sys.path.insert(0, str(APP))

HEX = re.compile(r"#[0-9a-fA-F]{6}\b")
RGB = re.compile(r"QColor\(\s*\d")
# 테마 밖에서 색을 정해도 되는 곳: 테마 자신, 빌드 때 아이콘 그리는 도구
ALLOWED = {"theme.py", "make_icon.py"}


def color_literals(text: str) -> list[str]:
    return HEX.findall(text) + RGB.findall(text)


class ThemeRulesTest(unittest.TestCase):
    def test_detector_catches_literals(self):
        # 검사기가 정말 잡는지 먼저(못 잡으면 아래 검사는 있으나 마나)
        self.assertEqual(len(color_literals('a.setStyleSheet("color: #c0392b;")\nQColor(255, 244, 200)')), 2)
        self.assertEqual(color_literals("theme.BAD  # 색은 테마에"), [])

    def test_no_color_literals_outside_theme(self):
        bad = {p.name: color_literals(p.read_text(encoding="utf-8")) for p in APP.glob("*.py") if p.name not in ALLOWED}
        self.assertEqual({k: v for k, v in bad.items() if v}, {})

    def test_qss_has_no_font_settings(self):
        # QSS 글꼴은 setFont() 를 이겨 크기가 어긋난다(피파 78 ③) — 글꼴은 theme.font() 로만
        import theme
        self.assertNotRegex(theme.QSS, r"font(-family|-size)?\s*:")

    def test_game_palettes_are_distinct_and_readable(self):
        import theme
        ps = {s: theme.palette(s) for s in ("civ6", "victoria3", "rimworld")}
        self.assertEqual(len({p["accent"] for p in ps.values()}), 3)                  # 게임마다 다르다
        self.assertEqual(len({p["bg"] for p in ps.values()}), 3)
        for slug, p in ps.items():
            # 강조색 위 글자: 밝은 색(금색·초록)엔 진한 글자, 어두운 색엔 흰 글자 — 대비가 큰 쪽
            light = theme.luma(p["accent"]) > theme.LIGHT_LUMA
            self.assertEqual(p["on_accent"], theme.TEXT_ON_LIGHT if light else theme.WHITE, slug)
            self.assertEqual(p["check"], theme.CHECK_DARK_SVG if light else theme.CHECK_SVG, slug)
            self.assertIn(p["accent"], theme.build_qss(p))
        self.assertTrue(theme.luma(ps["civ6"]["accent"]) > theme.LIGHT_LUMA)          # 금색은 밝은 쪽
        self.assertFalse(theme.luma(ps["victoria3"]["accent"]) > theme.LIGHT_LUMA)    # 진홍은 어두운 쪽
        self.assertEqual(theme.palette(None)["accent"], theme.ACCENT)
        self.assertEqual(theme.palette("없는-게임")["accent"], theme.ACCENT)
        self.assertEqual(theme.mix("#ffffff", "#000000", 0.5), "#808080")

    def test_assets_exist_and_are_bundled(self):
        import theme
        self.assertTrue(Path(theme.CHECK_DARK_SVG).is_file())
        import theme
        self.assertTrue(Path(theme.CHECK_SVG).is_file())
        self.assertIn("url(" + theme.CHECK_SVG + ")", theme.QSS)
        spec = (ROOT / "게임관리.spec").read_text(encoding="utf-8")
        self.assertIn("('apps/gamemgr/assets', 'assets')", spec)          # exe 에서 _MEIPASS/assets 로


if __name__ == "__main__":
    unittest.main()
