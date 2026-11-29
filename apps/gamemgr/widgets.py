"""작은 위젯. 콤보박스는 QComboBox 를 직접 쓰지 않고 이것만 쓴다(휠이 지나가면 값이 바뀌는 사고 — 피파·국방에서 겪었다)."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox


class NoScrollComboBox(QComboBox):
    def wheelEvent(self, e):
        e.ignore()
