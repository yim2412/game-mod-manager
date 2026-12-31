"""모드 순서 바꾸기 창(지금은 빅토리아 3). 순서만 고르고 파일은 쓰지 않는다 — [확인] 뒤 본 창의 [적용]이 쓴다."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

import theme
from model import move_ids, moved_ids, shown_name

ROLE_ID = Qt.ItemDataRole.UserRole


class OrderList(QListWidget):
    """끌어 놓으면 어디에 놓았는지만 알린다. 줄은 창이 순서 목록대로 다시 그린다.

    Qt 가 줄을 직접 옮기게 두면 화면과 순서 목록이 따로 놀 수 있다 → 놓기 동작을 Ignore 로 바꿔 Qt 의 옮기기·지우기를 막는다.
    """

    dropped = Signal(int)

    def drop_row(self, pos) -> int:
        """놓은 자리: 이 줄 앞에 넣는다. 줄의 아래 절반이면 그다음 줄 앞, 빈 곳이면 맨 뒤."""
        i = self.indexAt(pos)
        if not i.isValid():
            return self.count()
        return i.row() + (pos.y() > self.visualRect(i).center().y())

    def dropEvent(self, e):
        row = self.drop_row(e.position().toPoint())
        e.setDropAction(Qt.DropAction.IgnoreAction)
        e.accept()
        self.stopAutoScroll()                      # Qt 의 놓기를 부르지 않으므로 뒷정리도 여기서
        self.setState(QAbstractItemView.State.NoState)
        self.dropped.emit(row)


class OrderDialog(QDialog):
    def __init__(self, view, names: dict | None = None, parent=None):
        super().__init__(parent)
        self.view, self.names = view, names or {}
        self.order = list(view.order)
        self._mods = {m.id: m for m in view.mods}
        self.setWindowTitle("모드 순서 바꾸기")
        self.resize(640, 640)
        v = QVBoxLayout(self)
        head = QLabel("끌어서 옮기거나, 줄을 고르고 오른쪽 단추를 누르세요. Ctrl이나 Shift로 여러 개를 고릅니다.\n"
                      "흐린 줄은 꺼진 모드입니다. 플레이셋에 없는 모드는 나오지 않습니다.")
        head.setWordWrap(True)
        v.addWidget(head)
        body = QHBoxLayout()
        self.list = OrderList()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setAlternatingRowColors(True)
        self.list.dropped.connect(self._move, Qt.ConnectionType.QueuedConnection)   # 끌기가 다 끝난 뒤에 줄을 다시 그린다
        self.list.itemSelectionChanged.connect(self._buttons)
        body.addWidget(self.list, 1)
        side = QVBoxLayout()
        self.top_btn = QPushButton("맨 위로")
        self.top_btn.clicked.connect(lambda: self._move(0))
        self.up_btn = QPushButton("위로")
        self.up_btn.clicked.connect(lambda: self._move(max(self._rows()[0] - 1, 0)))
        self.down_btn = QPushButton("아래로")
        self.down_btn.clicked.connect(lambda: self._move(self._rows()[-1] + 2))
        self.bottom_btn = QPushButton("맨 아래로")
        self.bottom_btn.clicked.connect(lambda: self._move(len(self.order)))
        self.reset_btn = QPushButton("처음 순서로")
        self.reset_btn.setToolTip("지금 저장되어 있는 순서로 되돌립니다.")
        self.reset_btn.clicked.connect(self._reset)
        for b in (self.top_btn, self.up_btn, self.down_btn, self.bottom_btn):
            side.addWidget(b)
        side.addStretch(1)
        side.addWidget(self.reset_btn)
        body.addLayout(side)
        v.addLayout(body, 1)
        self.status = QLabel("")
        v.addWidget(self.status)
        box = QDialogButtonBox()
        self.ok_btn = box.addButton("확인", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok_btn.setObjectName("primary")
        box.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)
        self._fill()

    def _rows(self) -> list[int]:
        return sorted(i.row() for i in self.list.selectedIndexes())

    def _move(self, target: int):
        """고른 줄을 모아 target 번째 줄 앞에 넣는다."""
        picked = {self.order[r] for r in self._rows()}
        self.order = move_ids(self.order, picked, target)
        self._fill(picked)

    def _reset(self):
        self.order = list(self.view.saved_order)
        self._fill()

    def _fill(self, picked=frozenset()):
        moved = moved_ids(self.view.saved_order, self.order)
        scroll = self.list.verticalScrollBar().value()
        self.list.blockSignals(True)
        self.list.clear()
        for n, mod_id in enumerate(self.order, 1):
            m = self._mods[mod_id]
            it = QListWidgetItem(f"{n}.  {shown_name(self.names.get(mod_id) or m.title or '(이름 없음)')}")
            it.setData(ROLE_ID, mod_id)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)   # 줄 '위'가 아니라 줄 '사이'에만 놓는다
            if not self.view.want[mod_id]:
                it.setForeground(QBrush(QColor(theme.TEXT_DIM)))
            if mod_id in moved:
                it.setBackground(QBrush(QColor(theme.CHANGED_BG)))
            self.list.addItem(it)
            it.setSelected(mod_id in picked)
        self.list.blockSignals(False)
        self.list.verticalScrollBar().setValue(scroll)
        rows = self._rows()
        if rows:
            self.list.scrollToItem(self.list.item(rows[0]))
        self.status.setText(f"옮긴 모드 {len(moved)}개. 확인을 누른 뒤 본 창에서 적용을 눌러야 실제로 바뀝니다." if moved else "바꾼 순서 없음")
        self._buttons()

    def _buttons(self):
        rows, n = self._rows(), len(self.order)
        top = rows == list(range(len(rows)))                 # 고른 것이 없어도 참 → 단추가 꺼진다
        bottom = rows == list(range(n - len(rows), n))
        for b in (self.top_btn, self.up_btn):
            b.setEnabled(not top)
        for b in (self.down_btn, self.bottom_btn):
            b.setEnabled(not bottom)
        self.reset_btn.setEnabled(self.order != self.view.saved_order)
