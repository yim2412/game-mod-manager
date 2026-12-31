"""모드 목록 오른쪽의 상세 칸(2026-12-31 사용자 요청). 보여 주기만 한다 — 읽기는 model.GameView.detail 이 작업 스레드에서.

모드 이름·설명은 남이 쓴 글이다. HTML 로 해석되지 않게 전부 escape 해서 넣는다.
"""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout

import theme
from model import share, shown_name

NAMES_SHOWN = 12       # 한 갈래에서 바로 보여 줄 이름 수. 나머지는 '외 N개'
HINT = "왼쪽 목록에서 모드를 누르면 어떤 모드인지 여기에 보입니다."
SOURCES = {"workshop": "창작마당", "official": "공식", "local": "로컬"}


def _names(xs: list[str]) -> str:
    more = f" 외 {len(xs) - NAMES_SHOWN}개" if len(xs) > NAMES_SHOWN else ""
    return html.escape(", ".join(xs[:NAMES_SHOWN])) + more


def _head(s: str) -> str:
    return f'<p style="margin:16px 0 4px 0;color:{theme.TEXT_DIM}"><b>{html.escape(s)}</b></p>'


def _list(items: list[str]) -> str:
    return '<ul style="margin:0 0 0 -20px">' + "".join(f'<li style="margin:0 0 4px 0">{x}</li>' for x in items) + "</ul>"


def body_html(info, stale: bool, detail, needs: list[str], note: str | None, show_original: bool, error: str = "") -> str:
    """info: 써 넣은 설명(없을 수 있다) · detail: 모드 파일에서 읽은 것(아직 읽는 중이면 None)."""
    out = [_head("어떤 모드인가")]
    if info:
        out.append(f"<p>{html.escape(info.text)}</p>")
        if stale:
            out.append(f'<p style="color:{theme.WARN}">이 설명을 쓴 뒤 모드가 업데이트됐습니다. 지금 내용과 다를 수 있습니다.</p>')
        if info.effects:
            out += [_head("적용되는 것"), _list([html.escape(x) for x in info.effects])]
    else:
        out.append(f'<p style="color:{theme.TEXT_DIM}">아직 한국어 설명이 없습니다. 아래는 모드 파일에서 읽은 내용입니다.</p>')
    if error:
        out.append(f'<p style="color:{theme.WARN}">{html.escape(error)}</p>')
    elif detail is None:
        out.append(f'<p style="color:{theme.TEXT_DIM}">모드 파일을 읽는 중…</p>')
    else:
        for title, pick in (("추가하는 것", lambda g: g.added), ("바꾸는 것 (게임에 원래 있던 것)", lambda g: g.changed)):
            rows = [f"<b>{html.escape(g.label)}</b> {len(pick(g))}개: {_names(pick(g))}" for g in detail.groups if pick(g)]
            if rows:
                out += [_head(title), _list(rows)]
        if detail.notes:
            out += [_head("그 밖에"), _list([html.escape(x) for x in detail.notes])]
    if needs:
        out += [_head("필요한 모드"), _list([html.escape(x) for x in needs])]
    if note:
        out += [_head("주의"), f'<p style="color:{theme.WARN}">{html.escape(note)}</p>']
    if show_original and detail is not None and detail.original:
        out += [_head("제작자 설명 원문"), "<p>" + html.escape(detail.original).replace("\n", "<br>") + "</p>"]
    return "".join(out)


class DetailPane(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("detail")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 8, 8)
        self.name = QLabel("")
        self.name.setFont(theme.font(theme.PT_DETAIL, bold=True))
        self.original_name = QLabel("")
        self.meta = QLabel("")
        for lab in (self.name, self.original_name, self.meta):
            lab.setTextFormat(Qt.TextFormat.PlainText)      # 이름에 <b> 같은 것이 있어도 글자 그대로
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            v.addWidget(lab)
        self.meta.setStyleSheet(f"color: {theme.TEXT_DIM};")
        self.body = QTextBrowser()
        self.body.setOpenLinks(False)
        self.body.setFrameShape(QFrame.Shape.NoFrame)
        v.addWidget(self.body, 1)
        row = QHBoxLayout()
        self.original_btn = QPushButton("원문 보기")
        self.original_btn.setCheckable(True)
        self.original_btn.toggled.connect(self._toggle_original)
        self.page_btn = QPushButton("창작마당")
        self.page_btn.setToolTip("Steam 창작마당 페이지를 웹 브라우저로 엽니다.")
        self.page_btn.clicked.connect(self.open_page)
        self.folder_btn = QPushButton("폴더")
        self.folder_btn.setToolTip("모드 파일이 있는 폴더를 엽니다. 파일을 고치지는 마세요(Steam이 업데이트할 때 되돌립니다).")
        self.folder_btn.clicked.connect(self.open_folder)
        for b in (self.original_btn, self.page_btn, self.folder_btn):
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.clear()

    def clear(self):
        self.mod = None
        self._args = None
        self.name.setText("모드 상세")
        self.original_name.setText("")
        self.meta.setText(HINT)
        self.body.setHtml("")
        self._buttons()

    def show_mod(self, m, *, ko: str | None, kind: str, state: str, info, stale: bool, detail, needs: list[str], error: str = ""):
        new = self.mod is None or self.mod.id != m.id
        self.mod = m
        self.name.setText(shown_name(ko or m.title or "(이름 없음)"))
        self.original_name.setText(f"원본 이름: {shown_name(m.title or m.id)}")
        parts = [kind, SOURCES.get(m.source, m.source), state]
        if detail is not None:
            parts += [f"만든이 {detail.author}"] * bool(detail.author) + [f"버전 {detail.version}"] * bool(detail.version) \
                + [f"게임 {detail.game_version}용"] * bool(detail.game_version)
        self.meta.setText(" · ".join(parts))
        self._args = (info, stale, detail, needs, m.extra.get("note"), error)
        self._render(keep_scroll=not new)

    def _render(self, keep_scroll=True):
        *a, error = self._args
        at = self.body.verticalScrollBar().value() if keep_scroll else 0
        self.body.setHtml(body_html(*a, self.original_btn.isChecked(), error))
        self.body.verticalScrollBar().setValue(at)
        self._buttons()

    def _buttons(self):
        detail = self._args[2] if self._args else None
        self.original_btn.setEnabled(detail is not None and bool(detail.original))
        self.page_btn.setEnabled(self.mod is not None and bool(self.mod.workshop_id))
        self.folder_btn.setEnabled(self.folder() is not None)

    def _toggle_original(self, on: bool):
        self.original_btn.setText("원문 접기" if on else "원문 보기")
        if self._args:
            self._render()

    def folder(self) -> Path | None:
        if self.mod is None:
            return None
        p = Path(self.mod.path)
        p = p.parent if p.is_file() else p
        return p if p.is_absolute() and p.is_dir() else None      # 공식 DLC 는 게임 폴더 기준 상대 경로라 열 수 없다

    def open_page(self):
        if self.mod is not None and self.mod.workshop_id:
            QDesktopServices.openUrl(QUrl(share.WORKSHOP_URL.format(self.mod.workshop_id)))

    def open_folder(self):
        p = self.folder()
        if p is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
