"""번역 화면: 번역 서비스 설정 창, 번역 진행 창. 네트워크는 화면 스레드에서 하지 않는다(QThread).

번역 중 창을 닫으면 멈춤을 걸고 지금 묶음이 끝날 때까지 기다린다(번역 기억은 묶음마다 저장돼 날아가지 않는다).
"""

from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout)

import model
from translate import config, gemini
from widgets import NoScrollComboBox

KEY_URL = "https://aistudio.google.com/apikey"


class Call(QThread):
    """함수 하나를 다른 스레드에서. 끝나면 done(결과) 또는 failed(예외, traceback)."""

    done = Signal(object)
    failed = Signal(object, str)
    progress = Signal(int, int, int, int)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self))
        except BaseException as e:   # 스레드에서 난 예외가 프로그램을 내리지 않게
            self.failed.emit(e, traceback.format_exc())


def translate_error(e: BaseException) -> str:
    """번역 쪽 예외는 이미 사람 말이다. 나머지는 프로그램 공통 표로."""
    from core import secret
    from translate.providers import ProviderError
    if isinstance(e, (ProviderError, secret.SecretError, ValueError)):
        return str(e)
    return model.human_error(e)


class SettingsDialog(QDialog):
    def __init__(self, parent=None, transport=None):
        super().__init__(parent)
        self.setWindowTitle("번역 서비스")
        self.transport = transport       # 테스트가 가짜 통신을 넣는다
        self.cfg = config.load()
        self.call = None
        v = QVBoxLayout(self)
        v.addWidget(QLabel("모드를 번역할 서비스와 키를 정합니다. 키는 이 PC 의 Windows 계정으로 암호화해 저장합니다.\n"
                           "번역할 모드 글은 고른 서비스로 보내집니다(무료 요금제는 서비스 개선에 쓰일 수 있습니다)."))
        form = QFormLayout()
        self.provider = NoScrollComboBox()
        for k, name in config.PROVIDERS.items():
            self.provider.addItem(name, k)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("저장된 키 그대로 쓰기" if self.cfg.has_key else "키를 붙여 넣으세요")
        link = QLabel(f'<a href="{KEY_URL}">키 발급(Google AI Studio, 무료)</a>')
        link.setOpenExternalLinks(True)
        self.model = NoScrollComboBox()
        if self.cfg.model:
            self.model.addItem(self.cfg.model)
        self.check_btn = QPushButton("연결 확인")
        self.check_btn.clicked.connect(self.check)
        mrow = QHBoxLayout()
        mrow.addWidget(self.model, 1)
        mrow.addWidget(self.check_btn)
        form.addRow("서비스", self.provider)
        form.addRow("키", self.key)
        form.addRow("", link)
        form.addRow("모델", mrow)
        v.addLayout(form)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        self.save_btn = QPushButton("저장")
        self.save_btn.clicked.connect(self.save)
        cancel = QPushButton("취소")
        cancel.clicked.connect(self.reject)
        row.addWidget(self.save_btn)
        row.addWidget(cancel)
        v.addLayout(row)

    def _key(self) -> str:
        typed = self.key.text().strip()
        return typed if typed else (config.key_of(self.cfg) if self.cfg.has_key else "")

    def check(self):
        try:
            key = self._key()
        except Exception as e:
            self.status.setText(translate_error(e))
            return
        if not key:
            self.status.setText("키를 먼저 넣어 주세요.")
            return
        self.check_btn.setEnabled(False)
        self.status.setText("연결하는 중…")
        tr = self.transport
        self.call = Call(lambda _c: gemini.list_models(key, tr), self)
        self.call.done.connect(self._checked)
        self.call.failed.connect(lambda e, tb: (self.check_btn.setEnabled(True), self.status.setText(translate_error(e))))
        self.call.start()

    def _checked(self, models):
        self.check_btn.setEnabled(True)
        if not models:
            self.status.setText("이 키로 쓸 수 있는 모델이 없습니다.")
            return
        keep = self.model.currentText()
        self.model.clear()
        self.model.addItems(models)
        pick = keep if keep in models else gemini.pick_default(models)
        self.model.setCurrentText(pick)
        self.status.setText(f"연결됐습니다. 모델 {len(models)}개 · 고른 모델: {pick}")

    def save(self):
        if not self.model.currentText():
            self.status.setText("[연결 확인]을 눌러 모델을 먼저 고르세요.")
            return
        cfg = config.Config(provider=self.provider.currentData(), model=self.model.currentText(), key_enc=self.cfg.key_enc)
        if self.key.text().strip():
            config.set_key(cfg, self.key.text())
        if not cfg.has_key:
            self.status.setText("키를 넣어 주세요.")
            return
        config.save(cfg)
        self.accept()

    def done(self, r):
        if self.call is not None and self.call.isRunning():
            self.call.wait()
        super().done(r)


class TranslateDialog(QDialog):
    def __init__(self, job, parent=None, provider_factory=None, sleep=None):
        super().__init__(parent)
        self.setWindowTitle(f"번역 — {job.title}")
        self.job = job
        self.provider_factory = provider_factory or (lambda: config.make_provider(config.load()))
        self.sleep = sleep
        self.stop_flag = threading.Event()
        self.call = None
        self.result = None
        v = QVBoxLayout(self)
        head = QLabel(f"<b>{job.title}</b>")
        head.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(head)
        self.summary = QLabel(job.summary())
        v.addWidget(self.summary)
        self.bar = QProgressBar()
        self.bar.setRange(0, max(job.plan.requests, 1))
        self.bar.setValue(0)
        v.addWidget(self.bar)
        self.status = QLabel("시작을 누르면 번역합니다. 중간에 멈춰도 번역한 만큼은 남습니다.")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        self.start_btn = QPushButton("시작")
        self.start_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("멈춤")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        self.close_btn = QPushButton("닫기")
        self.close_btn.clicked.connect(self.close)
        for b in (self.start_btn, self.stop_btn, self.close_btn):
            row.addWidget(b)
        v.addLayout(row)
        if not job.plan.items:
            self.start_btn.setEnabled(False)
            self.status.setText("보낼 문구가 없습니다.")

    def running(self) -> bool:
        return self.call is not None and self.call.isRunning()

    def start(self):
        try:
            provider = self.provider_factory()
        except Exception as e:
            self.status.setText(translate_error(e) + "\n(메뉴 설정 → 번역 서비스 에서 키와 모델을 정해 주세요)")
            return
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status.setText("번역하는 중…")
        self.stop_flag.clear()

        def work(call):
            return self.job.run(provider, progress=lambda *a: call.progress.emit(*a), stop=self.stop_flag.is_set,
                                sleep=self.sleep)

        self.call = Call(work, self)
        self.call.progress.connect(self._progress)
        self.call.done.connect(self._done)
        self.call.failed.connect(self._failed)
        self.call.start()

    def stop(self):
        self.stop_flag.set()
        self.stop_btn.setEnabled(False)
        self.status.setText("지금 묶음이 끝나면 멈춥니다…")

    def _progress(self, done, total, ok, failed):
        self.bar.setRange(0, max(total, 1))
        self.bar.setValue(done)
        self.status.setText(f"묶음 {done}/{total} · 번역 {ok}개" + (f" · 기호가 맞지 않아 뺀 것 {failed}개" if failed else ""))

    def _done(self, r):
        self.result = r
        self.stop_btn.setEnabled(False)
        lines = [f"이번에 번역 {r.ok}개" + (f", 기호가 맞지 않아 원문으로 둔 것 {r.failed}개(다음에 다시 시도)" if r.failed else "")]
        if r.stopped:
            lines.append(r.stopped)
        if getattr(self.job, "names", False):
            lines.append(f"목록에 한국어 이름 {r.total_translated}개가 보입니다(창을 닫으면 새로 고칩니다).")
        elif r.out_dir:
            lines.append(f"번역 모드에 {r.total_translated}개를 담았습니다: {r.out_dir.name}")
            lines.append("런처를 켜서 번역 모드를 원본 바로 뒤에 켜 주세요.")
        self.status.setText("\n".join(lines))
        self.start_btn.setEnabled(bool(r.stopped))
        self.start_btn.setText("이어서")

    def _failed(self, e, tb):
        self.stop_btn.setEnabled(False)
        self.start_btn.setEnabled(True)
        self.status.setText("번역하지 못했습니다: " + translate_error(e))

    def closeEvent(self, e):
        if self.running():
            # 묶음 하나는 길어야 수십 초 — 기다렸다 닫는다(번역 기억은 묶음마다 저장된다)
            self.stop()
            self.call.wait()
        super().closeEvent(e)
