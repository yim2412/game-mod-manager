"""프리셋 창: 이름 붙인 모드 묶음을 저장·적용·공유·삭제.

적용은 코드 넣기 창(ShareDialog)을 프리셋 코드로 채워 연다 — 미리 보기·없는 모드 받기·백업·실행 중 거부가 그대로 따라온다.
프리셋 파일 쓰기는 core.presets 만(safeio). 이 창은 파일을 직접 쓰지 않는다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

import share_ui
import theme
from model import presets, share

ROLE_NAME = Qt.ItemDataRole.UserRole


class PresetDialog(QDialog):
    def __init__(self, view, names: dict | None = None, parent=None, *, share_dialog=None):
        super().__init__(parent)
        self.view, self.names = view, names or {}
        self._share_dialog = share_dialog or share_ui.ShareDialog
        self.applied = False
        self.setWindowTitle(f"프리셋 · {view.game.slug}")
        self.resize(640, 440)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("모드 묶음에 이름을 붙여 저장해 두고, 골라서 한 번에 적용하거나 코드로 나눕니다."))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["이름", "모드", "저장한 때"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(theme.ROW_H)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._buttons)
        self.table.itemDoubleClicked.connect(lambda _it: self.apply())
        v.addWidget(self.table, 1)
        self.status = QLabel("")
        v.addWidget(self.status)
        row = QHBoxLayout()
        self.save_btn = QPushButton("지금 상태로 저장…")
        self.save_btn.setObjectName("teal")
        self.save_btn.clicked.connect(self.save_current)
        self.add_btn = QPushButton("코드로 추가…")
        self.add_btn.setObjectName("violet")
        self.add_btn.clicked.connect(self.add_from_code)
        self.copy_btn = QPushButton("코드 복사")
        self.copy_btn.clicked.connect(self.copy_code)
        self.del_btn = QPushButton("삭제")
        self.del_btn.clicked.connect(self.delete)
        self.apply_btn = QPushButton("적용…")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self.apply)
        for b in (self.save_btn, self.add_btn):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.copy_btn, self.del_btn, self.apply_btn):
            row.addWidget(b)
        v.addLayout(row)
        self.refresh()

    # ---------- 목록 ----------
    def refresh(self, select: str | None = None):
        items = presets.load(self.view.game.slug)
        self.table.setRowCount(len(items))
        for r, p in enumerate(items):
            name = QTableWidgetItem(p.name)
            name.setData(ROLE_NAME, p.name)
            self.table.setItem(r, 0, name)
            n = QTableWidgetItem(f"{p.count()}개")
            n.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r, 1, n)
            self.table.setItem(r, 2, QTableWidgetItem(p.saved))
            if p.name == select:
                self.table.selectRow(r)
        if not items:
            self.status.setText("저장한 프리셋이 없습니다. [지금 상태로 저장…]으로 만들어 보세요.")
        self._buttons()

    def selected(self) -> presets.Preset | None:
        rows = self.table.selectionModel().selectedRows()
        if len(rows) != 1:
            return None
        return presets.get(self.view.game.slug, self.table.item(rows[0].row(), 0).data(ROLE_NAME))

    def _buttons(self):
        has = len(self.table.selectionModel().selectedRows()) == 1
        for b in (self.copy_btn, self.del_btn, self.apply_btn):
            b.setEnabled(has)
        # 체크만 하고 적용 안 한 것이 있으면 "지금 상태"가 무엇인지 헷갈린다 → 저장은 저장된 상태 기준이라고 알린다
        self.save_btn.setToolTip("체크만 하고 적용하지 않은 것은 빼고, 지금 저장된 상태를 담습니다."
                                 if self.view.dirty() else "지금 켜진 모드 묶음을 이름 붙여 저장합니다.")

    # ---------- 만들기 ----------
    def _ask_name(self, title: str, default: str = "") -> str | None:
        name, ok = QInputDialog.getText(self, title, "프리셋 이름:", text=default)
        return name if ok else None

    def _store(self, name: str, code: str) -> bool:
        slug = self.view.game.slug
        if presets.get(slug, " ".join(name.split())) is not None:
            if QMessageBox.question(self, "덮어쓸까요?", f"'{name}' 프리셋이 이미 있습니다. 덮어쓸까요?") \
                    != QMessageBox.StandardButton.Yes:
                return False
        try:
            p = presets.save(slug, name, code)
        except (presets.PresetError, share.ShareError) as e:
            self.status.setText(str(e))
            return False
        self.status.setText(f"저장했습니다: {p.name} (모드 {p.count()}개)")
        self.refresh(select=p.name)
        return True

    def save_current(self):
        name = self._ask_name("지금 상태로 저장")
        if name is not None:
            self._store(name, self.view.share_code())

    def add_from_code(self):
        code, ok = QInputDialog.getMultiLineText(self, "코드로 추가", "받은 공유 코드를 붙여 넣으세요:")
        if not ok:
            return
        try:
            shared = share.decode(code)
        except share.ShareError as e:
            self.status.setText(str(e))
            return
        if shared.slug != self.view.game.slug:
            self.status.setText(f"다른 게임의 코드입니다(코드: {shared.slug}).")
            return
        name = self._ask_name("코드로 추가", "받은 프리셋")
        if name is not None:
            self._store(name, code)

    # ---------- 쓰기 ----------
    def copy_code(self):
        p = self.selected()
        if p:
            QApplication.clipboard().setText(p.code)
            self.status.setText(f"'{p.name}' 코드를 복사했습니다({len(p.code)}자).")

    def delete(self):
        p = self.selected()
        if p and QMessageBox.question(self, "지울까요?", f"'{p.name}' 프리셋을 지웁니다. 모드 설정은 바뀌지 않습니다.") \
                == QMessageBox.StandardButton.Yes:
            presets.delete(self.view.game.slug, p.name)
            self.status.setText(f"지웠습니다: {p.name}")
            self.refresh()

    def apply(self):
        p = self.selected()
        if p is None:
            return
        if self.view.dirty():
            self.status.setText("체크만 하고 적용하지 않은 것이 있습니다. 먼저 적용하거나 되돌려 주세요.")
            return
        d = self._share_dialog(self.view, self.names, self, code=p.code, title=f"프리셋 적용 · {p.name}")
        d.exec()
        if getattr(d, "applied", None):
            self.applied = True
            self.status.setText(f"'{p.name}' 프리셋을 적용했습니다.")
