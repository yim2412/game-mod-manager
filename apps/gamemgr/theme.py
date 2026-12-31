"""화면 테마: 색·글꼴·글씨 크기·모서리·여백은 여기에만 둔다(2026-11-29 사용자: "그래픽적으로 꾸며줘").

- 글꼴은 맑은 고딕을 명시한다. 정하지 않으면 PC 마다 글꼴이 들쭉날쭉하다(피파에서 겪음). 한국어 Windows 에 늘 있어 넣지 않는다.
- **QSS 에 font-family·font-size 를 쓰지 않는다.** QSS 글꼴이 setFont() 를 이겨 크기가 어긋난다(피파 78 ③). 글꼴은 apply() 의
  setFont 와 font() 로만, 굵기도 QFont 로만.
- 여백·모서리 숫자는 4 의 배수.
- **게임별 테마**(2026-11-30 사용자: 게임마다 구별되게): 게임을 고르면 강조색·선택·체크·적용 버튼·배너가 그 게임 색으로,
  바탕에도 그 색을 아주 조금 섞는다. 색 묶음(palette) → build_qss 로 만든다. 강조색 위 글자는 대비로 흰색/진한색을 고른다.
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
CHECK_DARK_SVG = asset("check_dark.svg").as_posix()   # 밝은 강조색(금색·초록) 위 체크

FONT_FAMILY = "Malgun Gothic"
PT_BASE = 10            # 본문
PT_TITLE = 16           # 게임 제목
PT_DETAIL = 13          # 상세 칸의 모드 이름
PT_SIDE = 11            # 왼쪽 게임 목록

RADIUS = 8              # 버튼·입력 칸·표 테두리
RADIUS_SMALL = 4
ROW_H = 32              # 모드 목록 줄 높이
DETAIL_W = 420          # 상세 칸 처음 너비
DETAIL_MIN_W = 280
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
TEXT_ON_LIGHT = "#14171c"   # 밝은 강조색 위 글자
WHITE = "#ffffff"
ACCENT = "#4c8dff"      # 강조(적용 버튼·선택) — 게임을 고르기 전 기본
ACCENT_HOVER = "#6aa0ff"
ACCENT_SOFT = "#22324f" # 선택된 줄 바탕
ON_ACCENT = WHITE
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

# 게임마다 고유 색(왼쪽 목록 점·제목·게임별 테마). 없는 게임은 ACCENT
GAME_COLORS = {"civ6": "#e6b450", "victoria3": "#e85d75", "rimworld": "#9ccc65", "project-zomboid": "#ef5350",
               "oxygen-not-included": "#4dd0e1"}
# 모드 출처 글자 색
SOURCE_COLORS = {"official": VIOLET, "workshop": "#4fc3f7", "local": "#ffb74d", "dev": PINK}

# 게임별 테마를 만드는 비율(게임 색을 기본 색에 얼마나 섞는가)
TINT_BG = 0.04          # 바탕 — 분위기만
TINT_PANEL = 0.05       # 표·목록 바탕
TINT_BORDER = 0.14      # 테두리
TINT_SOFT = 0.24        # 선택된 줄·메뉴 바탕
TINT_BANNER = 0.30      # 배너 그라데이션 시작
HOVER_LIGHTEN = 0.18    # 강조 버튼에 마우스 — 흰색 쪽으로
LIGHT_LUMA = 0.55       # 이보다 밝은 강조색이면 위 글자를 진하게


def game_color(slug: str) -> str:
    return GAME_COLORS.get(slug, ACCENT)


def mix(a: str, b: str, t: float) -> str:
    """a 를 t 만큼, b 를 1-t 만큼."""
    ca, cb = QColor(a), QColor(b)
    return QColor(round(ca.red() * t + cb.red() * (1 - t)), round(ca.green() * t + cb.green() * (1 - t)),
                  round(ca.blue() * t + cb.blue() * (1 - t))).name()


def luma(c: str) -> float:
    q = QColor(c)
    return (0.2126 * q.red() + 0.7152 * q.green() + 0.0722 * q.blue()) / 255


def palette(slug: str | None = None, accent: str | None = None) -> dict[str, str]:
    """색 묶음. slug 가 없으면 기본(파랑), 있으면 그 게임 색으로."""
    base = {"bg": BG, "panel": PANEL, "panel_alt": PANEL_ALT, "border": BORDER, "accent": ACCENT,
            "accent_hover": ACCENT_HOVER, "accent_soft": ACCENT_SOFT, "on_accent": ON_ACCENT, "check": CHECK_SVG,
            "banner": ACCENT_SOFT}
    if slug is None:
        return base
    a = accent or game_color(slug)          # 게임 그림에서 뽑은 색이 있으면 그것(gameart)
    light = luma(a) > LIGHT_LUMA
    return {"bg": mix(a, BG, TINT_BG), "panel": mix(a, PANEL, TINT_PANEL), "panel_alt": mix(a, PANEL_ALT, TINT_PANEL),
            "border": mix(a, BORDER, TINT_BORDER), "accent": a, "accent_hover": mix(WHITE, a, HOVER_LIGHTEN),
            "accent_soft": mix(a, PANEL, TINT_SOFT), "on_accent": TEXT_ON_LIGHT if light else WHITE,
            "check": CHECK_DARK_SVG if light else CHECK_SVG, "banner": mix(a, BG, TINT_BANNER)}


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


def build_qss(p: dict[str, str]) -> str:
    bg, panel, alt, border = p["bg"], p["panel"], p["panel_alt"], p["border"]
    accent, hover, soft, on, check, banner = (p["accent"], p["accent_hover"], p["accent_soft"], p["on_accent"],
                                              p["check"], p["banner"])
    return f"""
QMainWindow, QDialog {{ background: {bg}; }}
QWidget {{ color: {TEXT}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {border}; padding: 4px; }}
QMenuBar {{ background: {bg}; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {soft}; }}
QMenu {{ background: {panel}; border: 1px solid {border}; }}
QStatusBar {{ background: {bg}; color: {TEXT_DIM}; }}
QSplitter::handle {{ background: {bg}; width: 4px; }}

QFrame#banner {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {banner}, stop:1 {bg});
                 border-left: 4px solid {accent}; border-radius: {RADIUS}px; }}
QFrame#banner QLabel {{ background: transparent; }}

QListWidget#side {{ background: {panel}; border: none; border-radius: {RADIUS}px; padding: 8px; outline: 0; }}
QListWidget#side::item {{ padding: {SIDE_ROW_PAD}px 12px; border-radius: {RADIUS}px; margin: 0 0 4px 0; }}
QListWidget#side::item:selected {{ background: {soft}; color: {TEXT}; border-left: 4px solid {accent}; }}
QListWidget#side::item:hover:!selected {{ background: {RAISED}; }}
QListWidget#side::item:disabled {{ color: {TEXT_OFF}; }}

QFrame#detail {{ background: {panel}; border: 1px solid {border}; border-radius: {RADIUS}px; }}
QFrame#detail QTextBrowser {{ background: transparent; border: none; }}
QPushButton:checked {{ background: {soft}; border: 1px solid {accent}; }}

QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {TEXT_DIM}; padding: 8px 16px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {accent}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QPushButton {{ background: {RAISED}; border: 1px solid {border}; border-radius: {RADIUS}px; padding: 8px 16px; }}
QPushButton:hover {{ background: {RAISED_HOVER}; }}
QPushButton:disabled {{ color: {TEXT_OFF}; background: {panel}; }}
QPushButton#teal {{ color: {TEAL}; border: 1px solid {TEAL}; }}
QPushButton#violet {{ color: {VIOLET}; border: 1px solid {VIOLET}; }}
QPushButton#amber {{ color: {AMBER}; border: 1px solid {AMBER}; }}
QPushButton#pink {{ color: {PINK}; border: 1px solid {PINK}; }}
QPushButton#teal:disabled, QPushButton#violet:disabled, QPushButton#amber:disabled, QPushButton#pink:disabled {{ color: {TEXT_OFF}; border: 1px solid {border}; }}
QPushButton#primary {{ background: {accent}; color: {on}; border: none; }}
QPushButton#primary:hover {{ background: {hover}; }}
QPushButton#primary:disabled {{ background: {RAISED}; color: {TEXT_OFF}; }}

QLineEdit, QPlainTextEdit, QComboBox {{ background: {panel}; border: 1px solid {border}; border-radius: {RADIUS}px;
                                       padding: 4px 8px; selection-background-color: {accent}; selection-color: {on}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border: 1px solid {accent}; }}
QComboBox QAbstractItemView {{ background: {panel}; border: 1px solid {border}; selection-background-color: {soft}; }}

QTableWidget, QListWidget {{ background: {panel}; alternate-background-color: {alt}; border: 1px solid {border};
                             border-radius: {RADIUS}px; gridline-color: transparent; outline: 0; }}
QListWidget::item {{ padding: 4px 8px; }}
QTableWidget::item:selected, QListWidget::item:selected {{ background: {soft}; color: {TEXT}; }}
QHeaderView::section {{ background: {panel}; color: {TEXT_DIM}; border: none; border-bottom: 1px solid {border};
                        padding: 8px; }}
QTableCornerButton::section {{ background: {panel}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: {RAISED_HOVER}; border-radius: {RADIUS_SMALL}px; min-height: 32px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 4px; }}
QScrollBar::handle:horizontal {{ background: {RAISED_HOVER}; border-radius: {RADIUS_SMALL}px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QCheckBox::indicator, QTableView::indicator {{ width: 16px; height: 16px; border-radius: {RADIUS_SMALL}px; }}
QCheckBox::indicator:unchecked, QTableView::indicator:unchecked {{ border: 1px solid {TEXT_DIM}; background: {bg}; }}
QCheckBox::indicator:checked, QTableView::indicator:checked {{ border: 1px solid {accent}; background: {accent};
                                                              image: url({check}); }}
QMessageBox QLabel {{ color: {TEXT}; }}
"""


QSS = build_qss(palette())


def _qpalette(p: dict[str, str]) -> QPalette:
    pal = QPalette()
    for role, c in [(QPalette.ColorRole.Window, p["bg"]), (QPalette.ColorRole.Base, p["panel"]),
                    (QPalette.ColorRole.AlternateBase, p["panel_alt"]), (QPalette.ColorRole.Button, RAISED),
                    (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.WindowText, TEXT),
                    (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, p["accent"]),
                    (QPalette.ColorRole.HighlightedText, p["on_accent"]), (QPalette.ColorRole.ToolTipBase, RAISED),
                    (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, TEXT_DIM)]:
        pal.setColor(role, QColor(c))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(TEXT_OFF))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(TEXT_OFF))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(TEXT_OFF))
    return pal


def apply(app, slug: str | None = None) -> None:
    """앱 전체에: Fusion + 팔레트(QSS 가 안 닿는 곳) + 기본 글꼴 + QSS. slug 를 주면 그 게임 테마."""
    app.setStyle("Fusion")
    p = palette(slug)
    app.setPalette(_qpalette(p))
    app.setFont(font())
    app.setStyleSheet(build_qss(p))


def apply_game(window, slug: str | None, accent: str | None = None) -> None:
    """게임을 고를 때마다(창이 부른다). 앱 전체가 아니라 그 창에만 — 창을 부모로 여는 대화상자도 따라온다.
    앱 전체(app.setStyleSheet)에 입히면 모든 위젯을 다시 그려 테스트가 17초 → 36초로 늘었다(실측)."""
    p = palette(slug, accent)
    window.setPalette(_qpalette(p))
    window.setStyleSheet(build_qss(p))

# 게임 그림 배너(gameart) — 왼쪽을 어둡게 덮어 글자가 읽히게. 바탕(BG) 색의 불투명도(0~255), 왼쪽 → 가운데 → 오른쪽
BANNER_SHADE = (235, 160, 50)
BANNER_SHADE_MID = 0.55   # 가운데 값의 자리(0~1)
BANNER_BAR = 6            # 왼쪽 강조색 막대 폭
