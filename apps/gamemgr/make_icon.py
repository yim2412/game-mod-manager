"""app_icon.ico 를 만든다(손으로 한 번 돌린다: python apps/gamemgr/make_icon.py). 그림 파일을 따로 받지 않으려고 Qt 로 그린다.

2026-11-29 테마에 맞춰 다시 그렸다: 파랑 → 보라 그라데이션 둥근 칸 + 흰 "게" + 아래 색 점 셋(모드를 켜고 끄는 느낌).
색은 theme.py 에서 가져온다(색 숫자는 테마에만).
"""

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import theme  # noqa: E402

SIZES = (256, 128, 64, 48, 32, 16)


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    m = size * 0.04
    rect = QRectF(m, m, size - 2 * m, size - 2 * m)
    g = QLinearGradient(QPointF(0, 0), QPointF(size, size))
    g.setColorAt(0.0, QColor(theme.ACCENT))
    g.setColorAt(1.0, QColor(theme.VIOLET))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(rect, size * 0.22, size * 0.22)
    f = QFont(theme.FONT_FAMILY)
    f.setPixelSize(int(size * 0.5))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(theme.ON_ACCENT))
    p.drawText(QRectF(0, -size * 0.06, size, size), Qt.AlignmentFlag.AlignCenter, "게")
    if size >= 32:   # 작은 크기에선 점이 뭉개져 글자만
        r = size * 0.055
        cy = size * 0.8
        for i, c in enumerate((theme.GOOD, theme.AMBER, theme.PINK)):
            cx = size * (0.38 + 0.12 * i)
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(cx, cy), r, r)
    p.end()
    return img


def make(out: Path) -> Path:
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (글꼴을 쓰려면 있어야 한다)
    big = draw(SIZES[0])
    if not big.save(str(out), "ICO"):
        raise RuntimeError(f"아이콘을 저장하지 못했다(ICO 플러그인?): {out}")
    big.save(str(out.with_suffix(".png")), "PNG")   # 눈으로 보는 견본(저장소에는 안 넣는다)
    return out


if __name__ == "__main__":
    print(make(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("app_icon.ico")))
