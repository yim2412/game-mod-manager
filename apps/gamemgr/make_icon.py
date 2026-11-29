"""app_icon.ico 를 만든다(빌드 스크립트가 없을 때만 부른다). 그림 파일을 따로 받지 않으려고 Qt 로 그린다."""

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter


def make(out: Path, size: int = 256) -> Path:
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (글꼴을 쓰려면 있어야 한다)
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#2c3e70"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(8, 8, size - 16, size - 16), size * 0.18, size * 0.18)
    f = QFont("Malgun Gothic")
    f.setPixelSize(int(size * 0.55))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(QRectF(0, 0, size, size * 0.96), Qt.AlignmentFlag.AlignCenter, "게")
    p.end()
    if not img.save(str(out), "ICO"):
        raise RuntimeError(f"아이콘을 저장하지 못했다(ICO 플러그인?): {out}")
    return out


if __name__ == "__main__":
    print(make(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("app_icon.ico")))
