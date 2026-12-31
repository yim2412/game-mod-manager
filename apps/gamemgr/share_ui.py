"""공유 코드 넣기 창: 코드 → 바뀔 것 보여 주기 → (없는 모드 구독해 받기) → 적용.

파일은 직접 쓰지 않는다 — GameView.apply_share(write_state 를 지남)만. Steam 구독은 steamugc.subscribe(따로 띄운 프로세스).
둘 다 작업 스레드(Call)에서 돈다. 도는 중에는 창을 닫지 않는다(쓰는 중·받는 중에 끊기면 상태를 알 수 없다).
"""

from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from model import human_error, share, steamugc
from translate_ui import Call

OPEN_PAGES_MAX = 20   # 자동 구독이 안 될 때 한 번에 여는 창작마당 페이지 수 상한(브라우저 탭 폭탄 방지)


class SubscribeCall(Call):
    event = Signal(object)


class ShareDialog(QDialog):
    def __init__(self, view, names: dict | None = None, parent=None, *, subscribe=None, code: str | None = None,
                 title: str | None = None):
        super().__init__(parent)
        self.view, self.names = view, names or {}
        self._subscribe = subscribe or steamugc.subscribe
        self.plan: share.Plan | None = None
        self.call: Call | None = None
        self.applied = None
        self.got: dict[str, str] = {}
        self.setWindowTitle(title or f"공유 코드 넣기 · {view.game.slug}")
        self.resize(640, 520)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("다른 사람이 보낸 공유 코드를 붙여 넣으세요. 코드에 있는 모드를 켜고, 코드에 없는 모드는 끕니다."))
        self.code = QPlainTextEdit()
        self.code.setPlaceholderText("GMM1-…")
        self.code.setMaximumHeight(90)
        v.addWidget(self.code)
        self.check_btn = QPushButton("코드 확인")
        self.check_btn.clicked.connect(self.check)
        v.addWidget(self.check_btn)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.get_btn = QPushButton("없는 모드 받기")
        self.get_btn.setToolTip("Steam 창작마당에서 구독해 받습니다. Steam 이 켜져 있어야 합니다.")
        self.get_btn.clicked.connect(self.get_missing)
        self.apply_btn = QPushButton("적용")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self.apply)
        self.close_btn = QPushButton("닫기")
        self.close_btn.clicked.connect(self.close)
        row.addWidget(self.get_btn)
        row.addStretch(1)
        row.addWidget(self.apply_btn)
        row.addWidget(self.close_btn)
        v.addLayout(row)
        self._buttons()
        if code:                       # 프리셋 적용: 코드를 채워 바로 확인까지(바뀔 것을 먼저 보여 준다)
            self.code.setPlainText(code)
            self.check()

    # ---------- 상태 ----------
    def busy(self) -> bool:
        return self.call is not None and self.call.isRunning()

    def _buttons(self):
        b, p = self.busy(), self.plan
        self.check_btn.setEnabled(not b)
        self.code.setReadOnly(b)
        self.get_btn.setEnabled(not b and p is not None and bool(p.missing_workshop))
        self.get_btn.setText(f"없는 모드 받기 ({len(p.missing_workshop)}개)" if p and p.missing_workshop else "없는 모드 받기")
        self.apply_btn.setEnabled(not b and p is not None and p.changes())
        self.close_btn.setEnabled(not b)

    def _name(self, m) -> str:
        return self.names.get(m.id) or m.title or m.id

    # ---------- 코드 확인 ----------
    def check(self):
        try:
            self.plan = self.view.share_plan(self.code.toPlainText())
        except share.ShareError as e:
            self.plan = None
            self.list.clear()
            self.summary.setText(str(e))
            self._buttons()
            return
        p = self.plan
        self.list.clear()
        for m in p.enable:
            self.list.addItem(f"켜기   {self._name(m)}")
        for m in p.disable:
            self.list.addItem(f"끄기   {self._name(m)}")
        for w in p.missing_workshop:
            self.list.addItem(f"없음   창작마당 {w}" + (f"  ({self.got[w]})" if w in self.got else ""))
        for x in p.missing_other:
            self.list.addItem(f"없음   {x}  (창작마당 모드가 아니라 받을 수 없습니다)")
        warns = self.view.warnings(p) if p.changes() else []
        for m, note in warns:
            self.list.addItem(f"주의   {self._name(m)}: {note}")
        parts = [f"켜기 {len(p.enable)}개", f"끄기 {len(p.disable)}개"]
        if p.missing_workshop or p.missing_other:
            parts.append(f"없는 모드 {len(p.missing_workshop) + len(p.missing_other)}개")
        if warns:
            parts.append(f"주의 {len(warns)}개")
        text = " · ".join(parts)
        if p.missing_workshop:
            text += ("\n없는 모드는 [없는 모드 받기]로 받은 뒤, 게임(런처)을 한 번 켰다 끄고 이 창에서 다시 [코드 확인]을 눌러야 켤 수 "
                     "있습니다. 지금 [적용]하면 있는 모드만 코드대로 바꿉니다.")
        elif not p.changes():
            text += "\n이미 코드와 같습니다."
        self.summary.setText(text)
        self._buttons()

    # ---------- 없는 모드 받기 ----------
    def get_missing(self):
        p = self.plan
        if not (p and p.missing_workshop):
            return
        ids = list(p.missing_workshop)
        ans = QMessageBox.question(
            self, "구독할까요?",
            f"창작마당 모드 {len(ids)}개를 내 Steam 계정으로 구독하고 받습니다.\n"
            "받는 동안 Steam 친구 목록에 이 게임을 하는 중으로 보일 수 있습니다.\n\n" + "\n".join(ids[:30]) +
            ("\n…" if len(ids) > 30 else ""))
        if ans != QMessageBox.StandardButton.Yes:
            return
        appid = self.view.game.appid

        def work(call):
            return self._subscribe(appid, ids, call.event.emit)

        self.call = SubscribeCall(work, self)
        self.call.event.connect(self._on_event)
        self.call.done.connect(self._got)
        self.call.failed.connect(self._get_failed)
        self.summary.setText(f"받는 중… 0/{len(ids)}")
        self.call.start()
        self._buttons()

    def _on_event(self, ev):
        w, kind = ev.get("id"), ev.get("event")
        if kind == "progress" and ev.get("total"):
            self.got[w] = f"받는 중 {ev['got'] * 100 // ev['total']}%"
        elif kind == steamugc.DONE:
            self.got[w] = "받음"
        elif kind == "subscribed":
            self.got[w] = "구독함"
        elif kind in (steamugc.STALLED, steamugc.TIMEOUT):
            self.got[w] = "못 받음"
        done = sum(1 for s in self.got.values() if s == "받음")
        self.summary.setText(f"받는 중… {done}/{len(self.plan.missing_workshop) if self.plan else 0}")
        self._refresh_missing()

    def _refresh_missing(self):
        for i in range(self.list.count()):
            it = self.list.item(i)
            for w, s in self.got.items():
                if it.text().startswith(f"없음   창작마당 {w}"):
                    it.setText(f"없음   창작마당 {w}  ({s})")

    def _got(self, out: dict):
        self.call = None
        ok = [w for w, s in out.items() if s == steamugc.DONE]
        bad = [w for w, s in out.items() if s != steamugc.DONE]
        for w in ok:
            self.got[w] = "받음"
        for w in bad:
            self.got[w] = "못 받음"
        self._refresh_missing()
        self._buttons()
        msg = f"받음 {len(ok)}개" + (f", 못 받음 {len(bad)}개" if bad else "") + "\n\n"
        msg += "받은 모드는 게임(런처)을 한 번 켰다 끈 뒤, 이 코드를 다시 넣으면 켤 수 있습니다."
        if bad:
            msg += "\n못 받은 모드는 창작마당 페이지를 열어 직접 구독해 주세요."
        self.summary.setText(msg)
        if bad and QMessageBox.question(self, "못 받은 모드", msg + "\n\n못 받은 모드의 창작마당 페이지를 열까요?") \
                == QMessageBox.StandardButton.Yes:
            self.open_pages(bad)

    def _get_failed(self, e, tb):
        self.call = None
        self._buttons()
        ids = self.plan.missing_workshop if self.plan else []
        msg = human_error(e)
        self.summary.setText(msg)
        if ids and QMessageBox.question(self, "자동으로 받지 못했습니다", msg + "\n\n창작마당 페이지를 열어 직접 구독할까요?") \
                == QMessageBox.StandardButton.Yes:
            self.open_pages(ids)

    def open_pages(self, ids):
        for w in list(ids)[:OPEN_PAGES_MAX]:
            QDesktopServices.openUrl(QUrl(share.WORKSHOP_URL.format(w)))

    # ---------- 적용 ----------
    def apply(self):
        p = self.plan
        if not (p and p.changes()):
            return
        ans = QMessageBox.question(
            self, "적용할까요?",
            f"켜기 {len(p.enable)}개, 끄기 {len(p.disable)}개를 바꿉니다.\n"
            "바꾸기 전에 설정과 세이브를 백업합니다. 게임(과 런처)은 꺼져 있어야 합니다.")
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.call = Call(lambda call: self.view.apply_share(p), self)
        self.call.done.connect(self._applied)
        self.call.failed.connect(self._apply_failed)
        self.summary.setText("적용하는 중… (백업 → 쓰기 → 확인)")
        self.call.start()
        self._buttons()

    def _applied(self, b):
        self.call = None
        self.applied = b
        self.plan = None
        self._buttons()
        self.summary.setText(f"적용했습니다. 문제가 있으면 '백업' 탭에서 되돌릴 수 있습니다.\n백업: {b}")
        self.list.clear()

    def _apply_failed(self, e, tb):
        self.call = None
        self._buttons()
        box = QMessageBox(QMessageBox.Icon.Warning, "적용하지 못했습니다", human_error(e), parent=self)
        box.setDetailedText(tb)
        box.exec()
        self.summary.setText(human_error(e))

    def closeEvent(self, ev):
        if self.busy():
            ev.ignore()       # 쓰는 중·받는 중에는 닫지 않는다(닫기 버튼도 꺼 둔다)
            return
        super().closeEvent(ev)
