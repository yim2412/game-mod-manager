"""화면 테마: 색·글꼴·글씨 크기·모서리·여백은 여기에만 둔다(2026-11-29 사용자: "그래픽적으로 꾸며줘").

- 글꼴은 맑은 고딕을 명시한다. 정하지 않으면 PC 마다 글꼴이 들쭉날쭉하다(피파에서 겪음). 한국어 Windows 에 늘 있어 넣지 않는다.
- **QSS 에 font-family·font-size 를 쓰지 않는다.** QSS 글꼴이 setFont() 를 이겨 크기가 어긋난다(피파 78 ③). 글꼴은 apply() 의
  setFont 와 font() 로만, 굵기도 QFont 로만.
- 여백·모서리 숫자는 4 의 배수.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette


def asset(name: str) -> Path:
    """그림 파일. 배포판은 spec 의 datas 목적지(assets)가 _MEIPASS 아래 — 상대 경로는 exe 에서 조용히 깨진다."""
    base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    return base / "assets" / name


CHECK_SVG = asset("check.svg").as_posix()   # QSS url() 은 / 경로라야 읽는다

FONT_FAMILY = "Malgun Gothic"
PT_BASE = 10            # 본문
PT_TITLE = 16           # 게임 제목
PT_SIDE = 11            # 왼쪽 게임 목록

RADIUS = 8              # 버튼·입력 칸·표 테두리
RADIUS_SMALL = 4
ROW_H = 32              # 모드 목록 줄 높이
CELL_PAD = 8            # 표 칸 좌우 여백(QSS ::item 여백은 줄 강조색을 덮어서 칸 너비로 준다)
SIDE_ROW_PAD = 8        # 게임 목록 한 줄의 위아래 여백

BG = "#14171c"          # 창 바탕
PANEL = "#1b1f26"       # 표·목록·입력 칸 바탕
PANEL_ALT = "#20252d"   # 표 줄무늬
RAISED = "#262c35"      # 버튼 바탕
RAISED_HOVER = "#2f3641"
BORDER = "#2d333d"
TEXT = "#e6e9ef"
TEXT_DIM = "#8b93a1"
TEXT_OFF = "#59606b"    # 지원 안 하는 게임 등
ACCENT = "#4c8dff"      # 강조(적용 버튼·선택)
ACCENT_HOVER = "#6aa0ff"
ACCENT_SOFT = "#22324f" # 선택된 줄 바탕
ON_ACCENT = "#ffffff"
GOOD = "#3ecf8e"        # 켜짐·꺼져 있음(게임)
BAD = "#ff6b6b"         # 실행 중·실패
WARN = "#f5b947"        # 주의
CHANGED_BG = "#3a3320"  # 바꾼 줄(적용 전) — 켜기·끄기가 아닌 변화(미정 등)
ON_BG = "#1d3a2d"       # 켤 줄(적용 전)
OFF_BG = "#3f2329"      # 끌 줄(적용 전)
TEAL = "#2dd4bf"
VIOLET = "#a78bfa"
AMBER = "#fbbf24"
PINK = "#f472b6"

# 게임마다 고유 색(왼쪽 목록 점·제목). 없는 게임은 ACCENT
GAME_COLORS = {"civ6": "#e6b450", "victoria3": "#e85d75", "rimworld": "#9ccc65", "project-zomboid": "#ef5350",
               "dont-starve-together": "#bcaaa4", "oxygen-not-included": "#4dd0e1", "darkest-dungeon": "#c62828",
               "wallpaper-engine": "#64b5f6", "meccha-chameleon": "#ba68c8"}
# 모드 출처 글자 색
SOURCE_COLORS = {"official": VIOLET, "workshop": "#4fc3f7", "local": "#ffb74d", "dev": "#f472b6"}


def game_color(slug: str) -> str:
    return GAME_COLORS.get(slug, ACCENT)


def font(pt: int = PT_BASE, bold: bool = False) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPointSize(pt)
    f.setBold(bold)
    return f


def qcolor(c: str) -> QColor:
    return QColor(c)


def dot_icon(color: str, size: int = 12):
    """왼쪽 게임 목록의 색 점."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


QSS = f"""
QMainWindow, QDialog {{ background: {BG}; }}
QWidget {{ color: {TEXT}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
QMenuBar {{ background: {BG}; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {ACCENT_SOFT}; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }}
QStatusBar {{ background: {BG}; color: {TEXT_DIM}; }}
QSplitter::handle {{ background: {BG}; width: 4px; }}

QListWidget#side {{ background: {PANEL}; border: none; border-radius: {RADIUS}px; padding: 8px; outline: 0; }}
QListWidget#side::item {{ padding: {SIDE_ROW_PAD}px 12px; border-radius: {RADIUS}px; margin: 0 0 4px 0; }}
QListWidget#side::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; border-left: 4px solid {ACCENT}; }}
QListWidget#side::item:hover:!selected {{ background: {RAISED}; }}
QListWidget#side::item:disabled {{ color: {TEXT_OFF}; }}

QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 8px 16px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QPushButton {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: {RADIUS}px; padding: 8px 16px; }}
QPushButton:hover {{ background: {RAISED_HOVER}; }}
QPushButton:disabled {{ color: {TEXT_OFF}; background: {PANEL}; }}
QPushButton#teal {{ color: {TEAL}; border: 1px solid {TEAL}; }}
QPushButton#violet {{ color: {VIOLET}; border: 1px solid {VIOLET}; }}
QPushButton#amber {{ color: {AMBER}; border: 1px solid {AMBER}; }}
QPushButton#pink {{ color: {PINK}; border: 1px solid {PINK}; }}
QPushButton#teal:disabled, QPushButton#violet:disabled, QPushButton#amber:disabled, QPushButton#pink:disabled {{ color: {TEXT_OFF}; border: 1px solid {BORDER}; }}
QPushButton#primary {{ background: {ACCENT}; color: {ON_ACCENT}; border: none; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: {RAISED}; color: {TEXT_OFF}; }}

QLineEdit, QPlainTextEdit, QComboBox {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
                                       padding: 4px 8px; selection-background-color: {ACCENT}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER}; selection-background-color: {ACCENT_SOFT}; }}

QTableWidget, QListWidget {{ background: {PANEL}; alternate-background-color: {PANEL_ALT}; border: 1px solid {BORDER};
                             border-radius: {RADIUS}px; gridline-color: transparent; outline: 0; }}
QListWidget::item {{ padding: 4px 8px; }}
QTableWidget::item:selected, QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QHeaderView::section {{ background: {PANEL}; color: {TEXT_DIM}; border: none; border-bottom: 1px solid {BORDER};
                        padding: 8px; }}
QTableCornerButton::section {{ background: {PANEL}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: {RAISED_HOVER}; border-radius: {RADIUS_SMALL}px; min-height: 32px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 4px; }}
QScrollBar::handle:horizontal {{ background: {RAISED_HOVER}; border-radius: {RADIUS_SMALL}px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QCheckBox::indicator, QTableView::indicator {{ width: 16px; height: 16px; border-radius: {RADIUS_SMALL}px; }}
QCheckBox::indicator:unchecked, QTableView::indicator:unchecked {{ border: 1px solid {TEXT_DIM}; background: {BG}; }}
QCheckBox::indicator:checked, QTableView::indicator:checked {{ border: 1px solid {ACCENT}; background: {ACCENT};
                                                              image: url({CHECK_SVG}); }}
QMessageBox QLabel {{ color: {TEXT}; }}
"""


def apply(app) -> None:
    """앱 전체에: Fusion + 팔레트(QSS 가 안 닿는 곳) + 기본 글꼴 + QSS."""
    app.setStyle("Fusion")
    pal = QPalette()
    for role, c in [(QPalette.ColorRole.Window, BG), (QPalette.ColorRole.Base, PANEL),
                    (QPalette.ColorRole.AlternateBase, PANEL_ALT), (QPalette.ColorRole.Button, RAISED),
                    (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.WindowText, TEXT),
                    (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, ACCENT),
                    (QPalette.ColorRole.HighlightedText, ON_ACCENT), (QPalette.ColorRole.ToolTipBase, RAISED),
                    (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, TEXT_DIM)]:
        pal.setColor(role, QColor(c))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(TEXT_OFF))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(TEXT_OFF))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(TEXT_OFF))
    app.setPalette(pal)
    app.setFont(font())
    app.setStyleSheet(QSS)
