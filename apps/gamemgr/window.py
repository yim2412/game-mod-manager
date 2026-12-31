"""메인 창. 파일은 직접 쓰지 않는다 — model.GameView.apply / backup.restore 만 부르고, 둘 다 작업 스레드에서 돈다."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from model import GameView, backups_of, game_entries, human_error, recent_log, shown_name
from model import adapter, backup  # 같은 core 모듈(경로는 model 이 잡는다)
from core import paths, safeio, settings
import detail_ui
import notice
import order_ui
import preset_ui
import share_ui
import theme
import translate_ui
import translation
import updatecheck
from translate import names
from version import RELEASES_URL, VERSION
from widgets import BannerFrame, NoScrollComboBox
import gameart
from workers import Runner

ROLE_ID = Qt.ItemDataRole.UserRole
CHANGED_BG = QBrush(QColor(theme.CHANGED_BG))
ON_BG = QBrush(QColor(theme.ON_BG))
OFF_BG = QBrush(QColor(theme.OFF_BG))
# 모드 표의 칸 차례
COL_ON, COL_ORDER, COL_NAME, COL_KIND, COL_SOURCE, COL_WID, COL_NOTE = range(7)
ALL_KINDS = "전체"
DETAIL_WAIT_MS = 120   # 줄을 고르고 이만큼 머물면 모드 파일을 읽는다
WARN_SHOWN = 5   # 적용 확인 창에 바로 보여 줄 주의 수. 나머지는 자세히 보기에
FILTERS = ["전체", "켜짐", "꺼짐", "기록 없음", "주의 있음", "바꾼 것"]
STATE_TEXT = {True: "켜짐", False: "꺼짐", None: "꺼짐(기록 없음)"}
# 문명 6에서 실측(2026-11-29): 구성에 기록이 없는 모드를 게임은 '비활성화 콘텐츠'에 둔다 → 화면도 꺼짐으로 보여 준다
UNDECIDED_TIP = "설정 기록 없음: 게임에서는 꺼진 것으로 보입니다(새로 받은 모드 등). 체크하면 켭니다."
ACTION_TEXT = {"write_state": "모드 변경", "backup": "백업", "restore": "되돌리기", "prune": "백업 정리",
               "fork": "수정본 만들기", "link": "링크", "unlink": "링크 풀기"}


def _item(text, align_center=False) -> QTableWidgetItem:
    it = QTableWidgetItem("" if text is None else str(text))
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if align_center:
        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return it


def _fit_screen(size: tuple[int, int], screen=None) -> tuple[int, int]:
    """처음 크기. 화면이 더 작으면 화면의 WINDOW_SCREEN_MAX 안으로 — 1366x768 노트북에서 창이 화면을 넘지 않게."""
    s = screen if screen is not None else QApplication.primaryScreen()
    if s is None:
        return size
    a = s.availableGeometry()
    cap = settings.WINDOW_SCREEN_MAX
    w, h = min(size[0], int(a.width() * cap)), min(size[1], int(a.height() * cap))
    return max(w, settings.WINDOW_MIN[0]), max(h, settings.WINDOW_MIN[1])   # 최소보다는 작게 잡지 않는다


def _style_table(t: QTableWidget) -> None:
    """세 표(모드·백업·기록)가 같은 모양: 줄 높이·격자 없음·줄무늬·한 줄."""
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(theme.ROW_H)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setWordWrap(False)


def _fit_columns(t: QTableWidget, cols) -> None:
    """내용 너비 + 여백. QSS ::item 여백은 줄 강조색을 덮어서 칸 너비로 준다(theme.CELL_PAD)."""
    for col in cols:
        t.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
        t.resizeColumnToContents(col)
        t.setColumnWidth(col, t.columnWidth(col) + theme.CELL_PAD * 2)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"게임관리 {VERSION}")
        settings_menu = self.menuBar().addMenu("설정")
        settings_menu.addAction("번역 서비스…", self.show_translate_settings)
        help_menu = self.menuBar().addMenu("도움말")
        help_menu.addAction("새 버전 확인…", lambda: self.start_update_check(force=True))
        help_menu.addAction("정보…", self.show_about)
        self._upd = None
        self._theme_slug = None
        self._moved: set[str] = set()   # 순서를 옮긴 모드(목록을 그릴 때 다시 잰다)
        self._kind_slug = None      # 종류 목록이 지금 어느 게임 것인지
        self._update_url = RELEASES_URL
        self.update_btn = QPushButton("")
        self.update_btn.setObjectName("primary")
        self.update_btn.setVisible(False)
        self.update_btn.clicked.connect(self.open_update_page)
        self.statusBar().addPermanentWidget(self.update_btn)
        self.setMinimumSize(*settings.WINDOW_MIN)   # 줄여도 이보다 작아지지 않는다(저장된 크기가 더 작아도)
        self.resize(*_fit_screen(settings.WINDOW_DEFAULT))
        self._detail_call = None    # 상세를 읽는 스레드(한 번에 하나)
        self._detail_view = None    # 그 스레드가 읽는 (view, 모드 id)
        self._detail_timer = QTimer(self)       # 방향키로 빠르게 훑을 때 지나가는 모드까지 읽지 않게
        self._detail_timer.setSingleShot(True)
        self._detail_timer.setInterval(DETAIL_WAIT_MS)
        self._detail_timer.timeout.connect(self._read_detail)
        self._restore_geometry()          # 지난번에 끈 크기·위치가 있으면 그것으로
        self.runner = Runner(self)
        self.runner.busy_changed.connect(self._on_busy)
        self.view: GameView | None = None
        self.names: dict = {}       # 모드 id → 한국어 이름(목록에 보여 줄 것)
        self.entry = None
        self._close_pending = False
        self._filling = False

        self.games = QListWidget()
        self.games.setObjectName("side")
        self.games.setFont(theme.font(theme.PT_SIDE))
        self.games.currentItemChanged.connect(self._pick_game)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._mods_tab(), "모드")
        self.tabs.addTab(self._backups_tab(), "백업")
        self.tabs.addTab(self._log_tab(), "기록")
        self.tabs.currentChanged.connect(lambda _i: self._refresh_side_tabs())

        split = QSplitter()
        split.addWidget(self.games)
        split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 820])
        self.games.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.games.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setCentralWidget(split)
        self._restore_detail_pane()
        self._fill_games()

    # ---------- 게임 목록 ----------
    def _fill_games(self):
        self.games.clear()
        try:
            entries = game_entries()
        except Exception as e:  # catalog.json 이 망가져도 창은 뜬다
            self.statusBar().showMessage(human_error(e))
            return
        # 지원하는 게임 먼저, 아직 지원 안 하는 게임은 "지원 예정" 아래에 이름만 흐리게(옛 판은 꼬리표가 잘렸다)
        ready = [e for e in entries if e.supported]
        later = [e for e in entries if not e.supported]
        for e in ready:
            it = QListWidgetItem(theme.dot_icon(self._accent(e.game)),
                                 e.title if e.installed else f"{e.title}  (설정 파일 없음)")
            it.setData(ROLE_ID, e)
            if not e.installed:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.games.addItem(it)
        if later:
            head = QListWidgetItem("지원 예정")
            head.setFlags(Qt.ItemFlag.NoItemFlags)
            head.setFont(theme.font(theme.PT_BASE - 1, bold=True))
            self.games.addItem(head)
            for e in later:
                it = QListWidgetItem(theme.dot_icon(theme.TEXT_OFF), e.title)
                it.setData(ROLE_ID, e)
                it.setToolTip("아직 지원하지 않는 게임입니다")
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                self.games.addItem(it)
        if self.games.count() and self.games.item(0).flags() & Qt.ItemFlag.ItemIsEnabled:
            self.games.setCurrentRow(0)

    @staticmethod
    def _accent(game) -> str:
        """왼쪽 목록 점·제목·테마의 색: 게임 그림에서 뽑은 색, 없으면 손으로 고른 색."""
        art = gameart.load(game.appid)
        return art.accent if art else theme.game_color(game.slug)

    def _pick_game(self, cur, _prev):
        if cur is None:
            return
        if self.view is not None and self.view.dirty():
            ans = QMessageBox.question(self, "바꾼 것이 있습니다", "적용하지 않은 변경이 있습니다. 버리고 다른 게임으로 갈까요?")
            if ans != QMessageBox.StandardButton.Yes:
                self.games.blockSignals(True)
                self.games.setCurrentItem(_prev)
                self.games.blockSignals(False)
                return
        self.entry = cur.data(ROLE_ID)
        self.reload()

    # ---------- 모드 탭 ----------
    def _mods_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        banner = self.banner = BannerFrame()   # 게임 그림 배너(gameart) — 그림이 없으면 QSS 의 #banner 그라데이션
        top = QHBoxLayout(banner)
        top.setContentsMargins(16, 8, 8, 8)
        self.title = QLabel("게임을 고르세요")
        self.title.setFont(theme.font(theme.PT_TITLE, bold=True))
        self.run_label = QLabel("")
        self.reload_btn = QPushButton("새로고침")
        self.reload_btn.clicked.connect(self.reload)
        top.addWidget(self.title)
        top.addWidget(self.run_label)
        top.addStretch(1)
        self.names_btn = QPushButton("이름 번역…")
        self.names_btn.setObjectName("amber")
        self.names_btn.setToolTip("목록의 모드 이름을 한국어로 번역합니다(설정 → 번역 서비스 의 키를 씁니다)")
        self.names_btn.clicked.connect(self.translate_names)
        self.copy_code_btn = QPushButton("공유 코드 복사")
        self.copy_code_btn.setObjectName("teal")
        self.copy_code_btn.setToolTip("지금 켜진 모드 묶음을 코드로 복사합니다. 다른 사람이 [코드 넣기]로 똑같이 맞출 수 있습니다.")
        self.copy_code_btn.clicked.connect(self.copy_share_code)
        self.put_code_btn = QPushButton("코드 넣기…")
        self.put_code_btn.setObjectName("violet")
        self.put_code_btn.setToolTip("받은 공유 코드대로 모드를 켜고 끕니다. 없는 모드는 받을 수 있습니다.")
        self.put_code_btn.clicked.connect(self.put_share_code)
        self.preset_btn = QPushButton("프리셋…")
        self.preset_btn.setObjectName("pink")
        self.preset_btn.setToolTip("모드 묶음에 이름을 붙여 저장하고, 골라서 한 번에 적용합니다.")
        self.preset_btn.clicked.connect(self.open_presets)
        top.addWidget(self.preset_btn)
        top.addWidget(self.copy_code_btn)
        top.addWidget(self.put_code_btn)
        top.addWidget(self.names_btn)
        top.addWidget(self.reload_btn)
        v.addWidget(banner)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("이름·창작마당 번호로 찾기")
        self.search.textChanged.connect(lambda _t: self._fill_table())
        self.filter = NoScrollComboBox()
        self.filter.addItems(FILTERS)
        self.filter.currentIndexChanged.connect(lambda _i: self._fill_table())
        bar.addWidget(QLabel("찾기"))
        bar.addWidget(self.search, 1)
        self.kind = NoScrollComboBox()
        self.kind.setSizeAdjustPolicy(NoScrollComboBox.SizeAdjustPolicy.AdjustToContents)   # 개수까지 안 잘리게
        self.kind.currentIndexChanged.connect(lambda _i: self._fill_table())
        self.kind_on_btn = QPushButton("모두 켜기")
        self.kind_on_btn.clicked.connect(lambda: self._set_shown(True))
        self.kind_off_btn = QPushButton("모두 끄기")
        self.kind_off_btn.clicked.connect(lambda: self._set_shown(False))
        bar.addWidget(QLabel("종류"))
        bar.addWidget(self.kind)
        bar.addWidget(self.kind_on_btn)
        bar.addWidget(self.kind_off_btn)
        bar.addWidget(QLabel("보기"))
        bar.addWidget(self.filter)
        self.order_btn = QPushButton("순서 바꾸기…")
        self.order_btn.setToolTip("모드를 읽는 순서를 바꿉니다. 적용을 눌러야 실제로 바뀝니다.")
        self.order_btn.clicked.connect(self.change_order)
        self.order_btn.hide()
        bar.addWidget(self.order_btn)
        self.detail_btn = QPushButton("상세")
        self.detail_btn.setCheckable(True)
        self.detail_btn.setChecked(True)
        self.detail_btn.setToolTip("고른 모드가 어떤 모드인지 오른쪽에 보여 줍니다. 누르면 접고 펼칩니다.")
        self.detail_btn.toggled.connect(self._toggle_detail)
        bar.addWidget(self.detail_btn)
        v.addLayout(bar)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["켜기", "순서", "이름", "종류", "출처", "창작마당", "바뀜 / 주의"])
        for col in (COL_NAME, COL_NOTE):   # 글이 왼쪽에 붙는 칸은 머리글도 왼쪽(가운데면 이름과 어긋나 보인다)
            self.table.horizontalHeaderItem(col).setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        _style_table(self.table)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        for col in (COL_ON, COL_ORDER, COL_KIND, COL_SOURCE, COL_WID):
            h.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)   # 내용 너비 + 여백(_fit_columns). QSS ::item 여백은 줄 강조색을 덮는다
        h.setSectionResizeMode(COL_NOTE, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(COL_NOTE, 180)
        self.table.itemChanged.connect(self._on_check)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_kind_menu)
        self.table.itemSelectionChanged.connect(self._show_detail)
        self.detail = detail_ui.DetailPane()
        self.detail.setMinimumWidth(theme.DETAIL_MIN_W)
        self.mod_split = QSplitter()
        self.mod_split.addWidget(self.table)
        self.mod_split.addWidget(self.detail)
        self.mod_split.setStretchFactor(0, 1)
        self.mod_split.setChildrenCollapsible(False)
        self.mod_split.setSizes([settings.WINDOW_DEFAULT[0] - theme.DETAIL_W, theme.DETAIL_W])
        v.addWidget(self.mod_split, 1)

        bottom = QHBoxLayout()
        self.pending_label = QLabel("")
        self.discard_btn = QPushButton("되돌리기")
        self.discard_btn.clicked.connect(self._discard)
        self.apply_btn = QPushButton("적용")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self._apply)
        bottom.addWidget(self.pending_label, 1)
        bottom.addWidget(self.discard_btn)
        bottom.addWidget(self.apply_btn)
        v.addLayout(bottom)
        self._update_pending()
        return w

    def reload(self):
        if self.entry is None or self.runner.busy():
            return
        if self.view is not None and self.view.dirty() and self.sender() is self.reload_btn:
            ans = QMessageBox.question(self, "다시 불러오기", "적용하지 않은 변경이 사라집니다. 다시 불러올까요?")
            if ans != QMessageBox.StandardButton.Yes:
                return
        game = self.entry.game
        self.title.setText(self.entry.title)
        art = gameart.load(game.appid)      # Steam 캐시의 게임 그림·그림에서 뽑은 색(없으면 None → 손으로 고른 색)
        accent = self._accent(game)
        self.title.setStyleSheet(f"color: {accent};")
        if self._theme_slug != game.slug:   # 게임이 바뀔 때만 — 스타일을 다시 입히는 일이라 비싸다
            theme.apply_game(self, game.slug, accent)
            self.banner.set_art(art)
            self._theme_slug = game.slug
        self.statusBar().showMessage("불러오는 중…")

        def load():
            v = GameView(game)
            v.load()
            return v, v.running(), names.korean_names(game, v.mods)

        self.runner.submit(load, done=self._loaded, failed=self._failed)

    def _loaded(self, result):
        other = self.view is None or self.view.game.slug != result[0].game.slug
        self.view, on, self.names = result
        if other:
            self.detail.clear()
        self.run_label.setText(f"● 실행 중: {', '.join(on)}" if on else "● 꺼져 있음")
        self.run_label.setStyleSheet(f"color: {theme.BAD if on else theme.GOOD};")
        self.table.setColumnHidden(COL_ORDER, not self.view.has_order)
        self.order_btn.setVisible(self.view.ad.REORDER)
        self._fill_kinds()
        self._fill_table()
        self._show_detail()
        self._refresh_side_tabs()
        n = len(self.view.mods)
        on_n = sum(1 for m in self.view.mods if m.extra.get("enabled"))
        self.statusBar().showMessage(f"모드 {n}개 · 켜짐 {on_n}" + (" · 게임이 켜져 있어 적용할 수 없습니다" if on else ""))

    # ---------- 상세 ----------
    def _detail_mod(self):
        """상세 칸에 보여 줄 모드: 고른 줄. 표를 다시 그려 고른 줄이 풀렸으면 보던 모드 그대로."""
        if self.view is None:
            return None
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        if rows:
            cur = self.table.currentRow()
            mod_id = self.table.item(cur if cur in rows else rows[0], COL_ON).data(ROLE_ID)
        elif self.detail.mod is not None:
            mod_id = self.detail.mod.id
        else:
            return None
        return next((m for m in self.view.mods if m.id == mod_id), None)

    def _show_detail(self):
        if not self.detail_btn.isChecked():
            return
        m = self._detail_mod()
        if m is None:
            return
        d = self.view.cached_detail(m.id)
        self._paint_detail(m, d)
        if d is None:
            self._detail_timer.start()

    def _paint_detail(self, m, d, error=""):
        v = self.view
        self.detail.show_mod(m, ko=self.names.get(m.id), kind=v.kinds[m.id].name, state=STATE_TEXT[m.extra.get("enabled")],
                             info=v.infos.get(m.id), stale=v.info_stale(m.id), detail=d,
                             needs=v.need_names(d, self.names) if d is not None else [], error=error)

    def _read_detail(self):
        """고른 모드 하나만 읽는다. 읽는 사이 다른 모드를 골랐으면 끝난 뒤 그것을 읽는다."""
        if self._detail_call is not None:
            return
        view, m = self.view, self._detail_mod()
        if m is None or view.cached_detail(m.id) is not None:
            return
        self._detail_view = (view, m.id)
        self._detail_call = translate_ui.Call(lambda call: view.detail(m), self)
        self._detail_call.done.connect(lambda d: self._detail_read(d, ""))
        self._detail_call.failed.connect(lambda e, tb: self._detail_read(None, f"모드 파일을 읽지 못했습니다: {human_error(e)}"))
        self._detail_call.start()

    def _detail_read(self, d, error):
        self._detail_call.wait()
        self._detail_call = None
        m = self._detail_mod()
        if m is not None and self._detail_view == (self.view, m.id):
            self._paint_detail(m, d, error)
        elif self.detail_btn.isChecked():
            self._show_detail()

    def _toggle_detail(self, on: bool):
        self.detail.setVisible(on)
        self._show_detail()

    # ---------- 종류 ----------
    def _fill_kinds(self):
        """있는 종류만 개수와 함께. 고르던 종류가 아직 있으면 그대로 두고, 다른 게임으로 갔으면 전체로."""
        slug = self.view.game.slug
        cur = self.kind.currentData() if self._kind_slug == slug else None
        self._kind_slug = slug
        self.kind.blockSignals(True)
        self.kind.clear()
        self.kind.addItem(ALL_KINDS, None)
        for name, n in self.view.kind_counts():
            self.kind.addItem(f"{name} ({n})", name)
        self.kind.setCurrentIndex(max(self.kind.findData(cur), 0))
        self.kind.blockSignals(False)

    def _shown_ids(self) -> list[str]:
        return [self.table.item(r, COL_ON).data(ROLE_ID) for r in range(self.table.rowCount())]

    def _set_shown(self, on: bool):
        """지금 표에 보이는 모드만 — 찾기·보기로 가려진 모드는 건드리지 않는다. 체크만 바꾸고, 파일은 적용에서."""
        if self.view is None or self.kind.currentData() is None or self.runner.busy():
            return
        n = self.view.set_many(self._shown_ids(), on)
        self._fill_table()
        self.statusBar().showMessage(f"{n}개를 {'켜기' if on else '끄기'}로 골랐습니다. 적용을 눌러야 실제로 바뀝니다." if n else "바꿀 모드가 없습니다.")

    def _kind_menu(self, ids: list[str]) -> QMenu:
        menu = QMenu(self)
        sub = menu.addMenu("종류 정하기" + (f" ({len(ids)}개)" if len(ids) > 1 else ""))
        now = {self.view.kinds[i].name for i in ids}
        for name in self.view.ad.KINDS:
            act = sub.addAction(name, lambda n=name: self._set_kind(ids, n))
            act.setCheckable(True)
            act.setChecked(now == {name})
        back = menu.addAction("자동 분류로 되돌리기", lambda: self._set_kind(ids, None))
        back.setEnabled(any(self.view.kinds[i].manual for i in ids))
        return menu

    def _show_kind_menu(self, pos):
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        if self.view is None or not rows or self.runner.busy():
            return
        self._kind_menu([self.table.item(r, COL_ON).data(ROLE_ID) for r in rows]).exec(self.table.viewport().mapToGlobal(pos))

    def _set_kind(self, ids: list[str], name: str | None):
        try:
            self.view.set_kind(ids, name)
        except Exception as e:
            self._show_error("종류를 저장하지 못했습니다", e, "")
            return
        self._fill_kinds()
        self._fill_table()
        self.statusBar().showMessage(f"{len(ids)}개의 종류를 {name or '자동 분류'}(으)로 바꿨습니다.")

    def _visible(self, m) -> bool:
        k = self.kind.currentData()
        if k is not None and self.view.kinds[m.id].name != k:
            return False
        q = self.search.text().strip().lower()
        if q and q not in (m.title or "").lower() and q not in self.names.get(m.id, "").lower() \
                and q != (m.workshop_id or "") and q not in m.id.lower():
            return False
        f = self.filter.currentText()
        want, orig = self.view.want[m.id], m.extra.get("enabled")
        return {"전체": True, "켜짐": want is True, "꺼짐": want is not True, "기록 없음": want is None,
                "주의 있음": bool(m.extra.get("note")), "바꾼 것": want != orig or m.id in self._moved}.get(f, True)

    def _fill_table(self):
        if self.view is None:
            return
        self._filling = True
        self.table.setRowCount(0)
        self._moved = {m.id for m in self.view.moved()}
        at = {i: n for n, i in enumerate(self.view.order, 1)}
        rows = [m for m in self.view.in_order() if self._visible(m)]
        self.table.setRowCount(len(rows))
        for r, m in enumerate(rows):
            chk = _item("")
            chk.setFlags(chk.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            chk.setData(ROLE_ID, m.id)
            self.table.setItem(r, COL_ON, chk)
            self.table.setItem(r, COL_ORDER, _item(at.get(m.id, ""), True))
            ko = self.names.get(m.id)
            name = _item(shown_name(ko or m.title or "(이름 없음)"))
            name.setToolTip(f"원래 이름: {shown_name(m.title)}" if ko else "")   # 한국어로 보일 때 원래 이름은 마우스를 올리면
            self.table.setItem(r, COL_NAME, name)
            k = self.view.kinds[m.id]
            kind = _item(k.name)
            kind.setToolTip(("직접 정한 종류입니다." if k.manual else "모드 파일을 보고 자동으로 정한 종류입니다.") +
                            " 줄을 오른쪽 클릭하면 바꿀 수 있습니다.")
            self.table.setItem(r, COL_KIND, kind)
            src = _item({"workshop": "창작마당", "official": "공식", "local": "로컬"}.get(m.source, m.source))
            src.setForeground(QBrush(QColor(theme.SOURCE_COLORS.get(m.source, theme.TEXT_DIM))))
            self.table.setItem(r, COL_SOURCE, src)
            wid = _item(m.workshop_id or "")
            wid.setForeground(QBrush(QColor(theme.TEXT_DIM)))
            self.table.setItem(r, COL_WID, wid)
            self.table.setItem(r, COL_NOTE, _item(""))
            self._paint_row(r, m)
        self._filling = False
        _fit_columns(self.table, (COL_ON, COL_ORDER, COL_KIND, COL_SOURCE, COL_WID))
        self._update_pending()

    def _paint_row(self, r, m):
        want, orig = self.view.want[m.id], m.extra.get("enabled")
        self.table.item(r, 0).setCheckState(Qt.CheckState.Checked if want else Qt.CheckState.Unchecked)
        self.table.item(r, 0).setToolTip(UNDECIDED_TIP if want is None else "")
        note = m.extra.get("note") or ("설정 기록 없음 (게임에서 꺼짐)" if want is None else "")
        moved = m.id in self._moved
        what = ([f"{STATE_TEXT[orig]} → {STATE_TEXT[want]}"] if want != orig else []) + (["순서 바뀜"] if moved else [])
        changed = bool(what)
        self.table.item(r, COL_NOTE).setText(" · ".join(what) + ("  ⚠ " + note if note else ""))
        self.table.item(r, COL_NOTE).setToolTip(note)
        self.table.item(r, COL_NOTE).setForeground(QBrush(QColor(theme.WARN)) if note and not changed else QBrush())
        bold = QFont(self.table.font())
        bold.setBold(changed)
        # 켤 줄은 초록, 끌 줄은 빨강 — 바꾼 방향이 색으로 보이게
        bg = QBrush() if not changed else CHANGED_BG if want == orig else ON_BG if want is True else OFF_BG if want is False else CHANGED_BG
        for c in range(self.table.columnCount()):
            it = self.table.item(r, c)
            it.setBackground(bg)
            it.setFont(bold)

    def _on_check(self, it: QTableWidgetItem):
        if self._filling or it.column() != 0 or self.view is None:
            return
        mod_id = it.data(ROLE_ID)
        self.view.set(mod_id, it.checkState() == Qt.CheckState.Checked)
        m = next(x for x in self.view.mods if x.id == mod_id)
        self._filling = True
        self._paint_row(it.row(), m)   # 화면은 언제나 model 이 가진 값으로 그린다(미정을 끄면 다시 미정)
        self._filling = False
        self._update_pending()

    def _update_pending(self):
        dirty = self.view is not None and self.view.dirty()
        if dirty:
            on, off = self.view.pending()
            moved = len(self.view.moved())
            self.pending_label.setText(f"바꿀 것: 켜기 {len(on)} · 끄기 {len(off)}" + (f" · 순서 {moved}" if moved else "")
                                       + "  (적용을 눌러야 실제로 바뀝니다)")
        else:
            self.pending_label.setText("바꾼 것 없음")
        busy = self.runner.busy()
        self.apply_btn.setEnabled(dirty and not busy)
        self.discard_btn.setEnabled(dirty and not busy)
        picked = self.view is not None and self.kind.currentData() is not None
        for b, word in ((self.kind_on_btn, "켭니다"), (self.kind_off_btn, "끕니다")):
            b.setEnabled(picked and not busy and self.table.rowCount() > 0)
            b.setToolTip(f"지금 보이는 모드 {self.table.rowCount()}개를 모두 {word}. 적용을 눌러야 실제로 바뀝니다." if picked else
                         "먼저 종류를 고르세요.")
        self.reload_btn.setEnabled(not busy and self.entry is not None)
        self.names_btn.setEnabled(not busy and self.view is not None)
        self.order_btn.setEnabled(not busy and self.view is not None)
        self.copy_code_btn.setEnabled(not busy and self.view is not None)
        self.preset_btn.setEnabled(not busy and self.view is not None)
        # 체크만 하고 적용 안 한 것이 있으면 코드 넣기를 막는다(적용 뒤 다시 불러오며 그 체크가 말없이 사라진다)
        self.put_code_btn.setEnabled(not busy and self.view is not None and not dirty)
        self.put_code_btn.setToolTip("먼저 바꾼 것을 적용하거나 되돌려 주세요." if dirty else
                                     "받은 공유 코드대로 모드를 켜고 끕니다. 없는 모드는 받을 수 있습니다.")

    # ---------- 이름 번역 ----------
    # 모드 '내용' 번역(번역 칸·[번역…])은 화면에서 뺐다(2026-11-29 사용자: 원한 것은 이름). 명령 gm.py tr-* 로는 남아 있다
    def show_translate_settings(self):
        translate_ui.SettingsDialog(self).exec()

    def translate_names(self):
        if self.view is None:
            return
        try:
            job = translation.NamesJob(self.view.game, self.view.mods)
        except Exception as e:
            self._show_error("이름 번역을 준비하지 못했습니다", e, "")
            return
        if not job.plan.items:
            QMessageBox.information(self, "이름 번역", "번역할 모드 이름이 없습니다(이미 한국어이거나 번역해 두었습니다).")
            return
        translate_ui.TranslateDialog(job, self).exec()
        self.reload()

    # ---------- 공유 코드 ----------
    def copy_share_code(self):
        if self.view is None:
            return
        code = self.view.share_code()
        QApplication.clipboard().setText(code)
        self.statusBar().showMessage(f"공유 코드를 복사했습니다({len(code)}자). 메신저 등에 붙여 넣어 보내세요.")

    def open_presets(self):
        if self.view is None:
            return
        d = preset_ui.PresetDialog(self.view, self.names, self)
        d.exec()
        if d.applied:
            self.reload()

    def change_order(self):
        if self.view is None or self.runner.busy():
            return
        d = order_ui.OrderDialog(self.view, self.names, self)
        if d.exec() == order_ui.OrderDialog.DialogCode.Accepted:
            self.view.set_order(d.order)
            self._fill_table()

    def put_share_code(self):
        if self.view is None or self.view.dirty():
            return
        dlg = share_ui.ShareDialog(self.view, self.names, self)
        dlg.exec()
        self.reload()

    def _discard(self):
        if self.view:
            self.view.discard()
            self._fill_table()

    def _apply(self):
        if not (self.view and self.view.dirty()):
            return
        on, off = self.view.pending()
        moved = self.view.moved()
        lines = [f"켜기  {m.title or m.id}" for m in on] + [f"끄기  {m.title or m.id}" for m in off]
        lines += [f"순서  {m.title or m.id}: {m.extra['position'] + 1} → {self.view.order.index(m.id) + 1}" for m in moved]
        warns = [f"⚠ {m.title or m.id}: {note}" for m, note in self.view.warnings()]
        box = QMessageBox(self)
        box.setWindowTitle("적용할까요?")
        box.setText(f"{self.entry.title}: 켜기 {len(on)}개, 끄기 {len(off)}개" + (f", 순서 {len(moved)}개" if moved else "") + "를 바꿉니다.\n"
                    "바꾸기 전에 설정과 세이브를 백업합니다. 게임(과 런처)은 꺼져 있어야 합니다."
                    + ("\n\n" + "\n".join(warns[:WARN_SHOWN]) if warns else "")
                    + (f"\n주의가 {len(warns) - WARN_SHOWN}개 더 있습니다. 자세히 보기에서 확인하세요."
                       if len(warns) > WARN_SHOWN else ""))
        box.setDetailedText("\n".join(lines + warns))
        box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Ok:
            return
        self.statusBar().showMessage("적용하는 중… (백업 → 쓰기 → 확인)")
        self.runner.submit(self.view.apply, done=self._applied, failed=self._apply_failed)

    def _applied(self, b):
        self._fill_table()
        self._refresh_side_tabs()
        self.statusBar().showMessage(f"적용했습니다. 바꾸기 전 백업: {b}")
        QMessageBox.information(self, "적용했습니다", f"바꿨습니다.\n문제가 있으면 '백업' 탭에서 되돌릴 수 있습니다.\n\n백업: {b}")

    def _apply_failed(self, e, tb):
        self.statusBar().showMessage("적용하지 못했습니다")
        self._refresh_side_tabs()
        if isinstance(e, adapter.StaleState):
            ans = QMessageBox.question(self, "다시 불러올까요?", human_error(e) + "\n\n지금 다시 불러올까요? (고른 것은 사라집니다)")
            if ans == QMessageBox.StandardButton.Yes:
                self.view.discard()
                self.reload()
            return
        self._show_error("적용하지 못했습니다", e, tb)

    def _failed(self, e, tb):
        self.statusBar().showMessage("불러오지 못했습니다")
        self._show_error("불러오지 못했습니다", e, tb)

    def _show_error(self, title, e, tb):
        box = QMessageBox(QMessageBox.Icon.Warning, title, human_error(e), parent=self)
        box.setDetailedText(tb)
        box.exec()

    # ---------- 백업·기록 탭 ----------
    def _backups_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("모드를 바꿀 때마다 설정 파일과 세이브를 자동으로 백업합니다. 되돌리기 전에도 지금 상태를 한 번 더 백업합니다."))
        self.btable = QTableWidget(0, 4)
        self.btable.setHorizontalHeaderLabels(["만든 시각", "이유", "파일", "보존"])
        _style_table(self.btable)
        self.btable.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.btable.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.btable.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.btable, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.verify_btn = QPushButton("온전한지 확인")
        self.verify_btn.clicked.connect(self._verify)
        self.restore_btn = QPushButton("이 백업으로 되돌리기…")
        self.restore_btn.clicked.connect(self._restore)
        row.addWidget(self.verify_btn)
        row.addWidget(self.restore_btn)
        v.addLayout(row)
        return w

    def _log_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self.ltable = QTableWidget(0, 4)
        self.ltable.setHorizontalHeaderLabels(["시각", "작업", "내용", "결과"])
        _style_table(self.ltable)
        self.ltable.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.ltable, 1)
        return w

    def _refresh_side_tabs(self):
        if self.entry is None:
            return
        slug = self.entry.game.slug
        try:
            bs = backups_of(slug)
            logs = recent_log(slug)
        except Exception as e:
            self.statusBar().showMessage(human_error(e))
            return
        self.btable.setRowCount(len(bs))
        for r, b in enumerate(bs):
            self.btable.setItem(r, 0, _item(b["created"]))
            it = _item(b["reason"])
            it.setData(ROLE_ID, b["dir"])
            self.btable.setItem(r, 1, it)
            self.btable.setItem(r, 2, _item(b["files"], True))
            self.btable.setItem(r, 3, _item("보존" if b["keep"] else "", True))
        self.ltable.setRowCount(len(logs))
        for r, e in enumerate(logs):
            self.ltable.setItem(r, 0, _item(e.get("at")))
            self.ltable.setItem(r, 1, _item(ACTION_TEXT.get(e.get("action"), e.get("action"))))
            self.ltable.setItem(r, 2, _item(e.get("reason") or e.get("title") or e.get("dir") or ""))
            ok = e.get("ok", True)
            res = _item("성공" if ok else "실패: " + str(e.get("error", "")))
            if not ok:
                res.setForeground(QBrush(QColor(theme.BAD)))
            self.ltable.setItem(r, 3, res)
        _fit_columns(self.btable, (0, 2, 3))
        _fit_columns(self.ltable, (0, 1, 3))

    def _picked_backup(self):
        rows = self.btable.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(self, "백업을 고르세요", "목록에서 백업 하나를 고른 뒤 눌러 주세요.")
            return None
        return self.btable.item(rows[0].row(), 1).data(ROLE_ID)

    def _verify(self):
        d = self._picked_backup()
        if d is None:
            return
        self.runner.submit(backup.verify, d, done=lambda probs: QMessageBox.information(
            self, "확인 결과", "온전합니다." if not probs else "문제 {}건:\n".format(len(probs)) + "\n".join(probs[:10])),
            failed=lambda e, tb: self._show_error("확인하지 못했습니다", e, tb))

    def _restore(self):
        d = self._picked_backup()
        if d is None:
            return
        try:
            plan = backup.restore(d)["plan"]  # 미리 보기 — manifest 만 읽는다
        except Exception as e:
            self._show_error("백업을 읽지 못했습니다", e, "")
            return
        box = QMessageBox(self)
        box.setWindowTitle("되돌릴까요?")
        box.setText("이 백업 시점으로 되돌립니다. 되돌리기 전에 지금 상태를 한 번 더 백업합니다.\n게임(과 런처)은 꺼져 있어야 합니다.")
        box.setDetailedText("\n".join(f"{src}\n  → {what}" for src, what in plan))
        box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Ok:
            return
        exe = self.entry.game.exe
        self.statusBar().showMessage("되돌리는 중…")
        self.runner.submit(lambda: backup.restore(d, yes=True, exe=exe), done=self._restored,
                           failed=lambda e, tb: (self._refresh_side_tabs(), self._show_error("되돌리지 못했습니다", e, tb)))

    def _restored(self, r):
        QMessageBox.information(self, "되돌렸습니다", f"되돌렸습니다. 되돌리기 전 상태도 백업해 두었습니다:\n{r['pre_backup']}")
        self.reload()

    # ---------- 안내 ----------
    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle("게임관리 정보")
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(notice.about_html())
        box.exec()

    def show_first_notice(self):
        """처음 켰을 때 한 번만. 확인을 눌러야 다시 안 뜬다."""
        if notice.seen():
            return
        box = QMessageBox(self)
        box.setWindowTitle("게임관리를 처음 켜셨습니다")
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(notice.TERMS_HTML)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        if box.exec() == QMessageBox.StandardButton.Ok:
            notice.mark_seen()

    # ---------- 바쁨·닫기 ----------
    def _on_busy(self, busy: bool):
        self._update_pending()
        self.verify_btn.setEnabled(not busy)
        self.restore_btn.setEnabled(not busy)
        self.games.setEnabled(not busy)
        if not busy and self._close_pending:
            self.close()

    def closeEvent(self, e):
        if self.runner.busy():
            # 쓰는 도중에 끊지 않는다. 끝나면 닫는다
            self._close_pending = True
            self.statusBar().showMessage("작업이 끝나면 닫습니다…")
            e.ignore()
            return
        if self.view is not None and self.view.dirty():
            ans = QMessageBox.question(self, "닫을까요?", "적용하지 않은 변경이 있습니다. 버리고 닫을까요?")
            if ans != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
        self.runner.wait()
        if self._upd is not None:
            self._upd.wait()          # 새 버전 확인 스레드(시간 제한 5초)를 남겨 두고 닫으면 Qt 가 경고하며 죽는다
        self._detail_timer.stop()
        if self._detail_call is not None:
            self._detail_call.wait()
        self._save_geometry()
        e.accept()

    # ---------- 창 크기 기억 ----------
    def _geometry_file(self):
        return paths.app_home() / settings.WINDOW_FILE

    def _save_geometry(self):
        """끌 때 크기·위치(최대화 포함)를 남긴다. 못 남겨도 끄는 것은 막지 않는다."""
        import base64
        import json
        try:
            data = base64.b64encode(bytes(self.saveGeometry())).decode("ascii")
            safeio.write_text_atomic(self._geometry_file(), json.dumps({
                "geometry": data, "detail": {"open": self.detail_btn.isChecked(), "sizes": self.mod_split.sizes()}}))
        except OSError:
            pass

    def _restore_geometry(self) -> bool:
        """지난번 크기로. 파일이 없거나 깨졌으면 기본 크기 그대로(화면 밖 위치는 Qt 가 화면 안으로 맞춘다)."""
        import base64
        import binascii
        import json
        from PySide6.QtCore import QByteArray
        try:
            raw = json.loads(self._geometry_file().read_text(encoding="utf-8"))["geometry"]
            return bool(self.restoreGeometry(QByteArray(base64.b64decode(raw, validate=True))))
        except (OSError, ValueError, KeyError, TypeError, binascii.Error):
            return False

    def _restore_detail_pane(self):
        """상세 칸을 접어 뒀는지와 너비. 기록이 없거나 깨졌으면 펼친 채 기본 너비."""
        import json
        try:
            d = json.loads(self._geometry_file().read_text(encoding="utf-8"))["detail"]
            sizes = [int(x) for x in d["sizes"]]
            if len(sizes) == 2 and all(x > 0 for x in sizes):      # 접은 채 끄면 0 이 적힌다
                self.mod_split.setSizes(sizes)
            self.detail_btn.setChecked(bool(d["open"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass

    # ---------- 새 버전 확인 ----------
    def start_update_check(self, checker=None, *, force=False):
        """켤 때 한 번(main 이 부른다 — 테스트는 가짜 checker 로). 하루 한 번만 실제로 묻는다(updatecheck)."""
        if self._upd is not None and self._upd.isRunning():
            return
        checker = checker or (lambda: updatecheck.check(force=force))
        self._upd = translate_ui.Call(lambda call: checker(), self)
        self._upd.done.connect(lambda r: self._update_result(r, force))
        self._upd.failed.connect(lambda e, tb: self._update_result(updatecheck.Result(updatecheck.UNKNOWN), force))
        self._upd.start()

    def _update_result(self, r, asked: bool):
        if r.status == updatecheck.NEWER:
            self._update_url = r.url
            self.update_btn.setText(f"새 버전 {r.tag} 받기")
            self.update_btn.setVisible(True)
        if not asked:
            return
        if r.status == updatecheck.NEWER:
            if QMessageBox.question(self, "새 버전", f"새 버전 {r.tag} 이 나왔습니다(지금 {VERSION}).\n받는 페이지를 열까요?") \
                    == QMessageBox.StandardButton.Yes:
                self.open_update_page()
        elif r.status == updatecheck.LATEST:
            QMessageBox.information(self, "새 버전", f"최신 버전입니다(v{VERSION}).")
        else:
            QMessageBox.information(self, "새 버전", "새 버전을 확인하지 못했습니다. 인터넷 연결을 확인해 주세요.")

    def open_update_page(self):
        QDesktopServices.openUrl(QUrl(self._update_url))
