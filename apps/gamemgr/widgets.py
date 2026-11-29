"""작은 위젯. 콤보박스는 QComboBox 를 직접 쓰지 않고 이것만 쓴다(휠이 지나가면 값이 바뀌는 사고 — 피파·국방에서 겪었다)."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFrame


class NoScrollComboBox(QComboBox):
    def wheelEvent(self, e):
        e.ignore()


class BannerFrame(QFrame):
    """게임 배너. 그림(gameart.Art)이 있으면 그림을 채우고 왼쪽을 어둡게 덮어 로고를 얹는다. 없으면 QSS(#banner) 대로.

    자식 위젯(제목·버튼)은 그림 위에 그대로 그려진다. 로고가 있으면 그 폭만큼 왼쪽 여백을 늘린다(set_art).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("banner")
        self.art = None
        self._margins = None

    def set_art(self, art, base_margins=(16, 8, 8, 8)):
        import gameart
        self.art = art
        left = base_margins[0]
        if art is not None and art.logo is not None:
            left += self._logo_size()[0] + 16
        self.layout().setContentsMargins(left, *base_margins[1:])
        self.setMinimumHeight(gameart.BANNER_H if art is not None else 0)
        self.update()

    def _logo_size(self):
        import gameart
        lg = self.art.logo
        h = gameart.BANNER_H - 32
        w = round(lg.width() * h / max(lg.height(), 1))
        return min(w, 240), h

    def paintEvent(self, e):
        if self.art is None:
            return super().paintEvent(e)
        import theme
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, theme.RADIUS, theme.RADIUS)
        p.setClipPath(clip)
        hero = self.art.hero.scaled(self.width(), self.height(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                    Qt.TransformationMode.SmoothTransformation)
        p.drawImage(0, 0, hero, (hero.width() - self.width()) // 2, (hero.height() - self.height()) // 3,
                    self.width(), self.height())
        bg = QColor(theme.BG)
        g = QLinearGradient(0, 0, self.width(), 0)
        for pos, alpha in zip((0.0, theme.BANNER_SHADE_MID, 1.0), theme.BANNER_SHADE):
            bg.setAlpha(alpha)
            g.setColorAt(pos, QColor(bg))
        p.fillRect(r, g)
        p.fillRect(QRectF(0, 0, theme.BANNER_BAR, self.height()), QColor(self.art.accent))
        if self.art.logo is not None:
            w, h = self._logo_size()
            lg = self.art.logo.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawImage(16 + theme.BANNER_BAR, (self.height() - lg.height()) // 2, lg)
        p.end()
