"""Visual identity: colour palette, typography and the global Qt style sheet."""

# Palette ---------------------------------------------------------------------
BG0 = "#0A0F1F"        # window background (deep navy)
BG1 = "#0F1530"        # sidebar / bars
BG2 = "#151D3B"        # cards / panels
BG3 = "#1C2650"        # hover
BG4 = "#25315F"        # pressed / selected
BORDER = "#222C55"
BORDER_HI = "#34407A"
TEXT = "#E8EBF7"
TEXT2 = "#A6AECB"
TEXT3 = "#6C7499"
ACCENT = "#7C5CFF"     # purple
ACCENT_HI = "#9277FF"
ACCENT2 = "#4C8DFF"    # blue
SUCCESS = "#22C55E"
WARNING = "#F5B544"
DANGER = "#EF4444"
NEUTRAL = "#5B648A"
CANVAS = "#FFFFFF"
CANVAS_SURROUND = "#0C1228"

STATUS_COLORS = {"ok": SUCCESS, "warn": WARNING, "error": DANGER, "off": NEUTRAL}

PEN_COLORS = [
    ("Ink black", (17, 24, 39)),
    ("Royal blue", (37, 99, 235)),
    ("Crimson", (220, 38, 38)),
    ("Emerald", (22, 163, 74)),
    ("Violet", (124, 58, 237)),
    ("Amber", (245, 158, 11)),
    ("Pink", (219, 39, 119)),
    ("Teal", (13, 148, 136)),
]
PEN_SIZES = [("Fine", 3), ("Medium", 6), ("Bold", 12)]
ERASER_SIZES = [("Small", 16), ("Medium", 36), ("Large", 72)]

FONT_FAMILY = "Inter, 'Segoe UI', 'SF Pro Display', 'Helvetica Neue', Ubuntu, Arial, sans-serif"


def stylesheet() -> str:
    return f"""
* {{ font-family: {FONT_FAMILY}; color: {TEXT}; outline: none; }}
QMainWindow, #Root {{ background: {BG0}; }}
QWidget {{ font-size: 13px; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {BG3}; color: {TEXT}; border: 1px solid {BORDER_HI};
            border-radius: 6px; padding: 6px 9px; font-size: 12px; }}

/* typography helpers */
QLabel[role="h1"] {{ font-size: 28px; font-weight: 700; letter-spacing: -0.4px; }}
QLabel[role="h2"] {{ font-size: 18px; font-weight: 650; }}
QLabel[role="h3"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {TEXT2}; }}
QLabel[role="faint"] {{ color: {TEXT3}; font-size: 11px; font-weight: 600;
                       letter-spacing: 1.2px; }}
QLabel[role="mono"] {{ font-family: 'JetBrains Mono', Consolas, 'DejaVu Sans Mono', monospace;
                      color: {TEXT}; font-size: 12px; }}

/* surfaces */
#Sidebar {{ background: {BG1}; border-right: 1px solid {BORDER}; }}
#TopBar {{ background: {BG1}; border-bottom: 1px solid {BORDER}; }}
#Panel {{ background: {BG1}; border-left: 1px solid {BORDER}; }}
#LeftPanel {{ background: {BG1}; border-right: 1px solid {BORDER}; }}
QFrame[card="true"] {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 14px; }}
QFrame[card="hero"] {{ border: 1px solid {BORDER_HI}; border-radius: 18px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1A1F4A, stop:1 #131A3A); }}
QFrame[floating="true"] {{ background: rgba(15, 21, 48, 235); border: 1px solid {BORDER_HI};
                          border-radius: 14px; }}
QFrame[sep="true"] {{ background: {BORDER}; }}

/* buttons */
QPushButton {{ background: {BG3}; border: 1px solid {BORDER_HI}; border-radius: 10px;
              padding: 9px 16px; font-weight: 600; }}
QPushButton:hover {{ background: {BG4}; border-color: #46528F; }}
QPushButton:pressed {{ background: #2C3A70; }}
QPushButton:disabled {{ color: {TEXT3}; background: {BG2}; border-color: {BORDER}; }}
QPushButton[kind="primary"] {{ border: none; color: white;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 #6A6CFF); }}
QPushButton[kind="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_HI}, stop:1 #7E84FF); }}
QPushButton[kind="primary"]:pressed {{ background: #6A4CF0; }}
QPushButton[kind="primary"]:disabled {{ background: #3A3570; color: #9A96C8; }}
QPushButton[kind="hero"] {{ border: none; color: white; font-size: 16px; font-weight: 700;
    padding: 16px 28px; border-radius: 14px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2}); }}
QPushButton[kind="hero"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_HI}, stop:1 #649CFF); }}
QPushButton[kind="ghost"] {{ background: transparent; border: 1px solid transparent; }}
QPushButton[kind="ghost"]:hover {{ background: {BG3}; border-color: {BORDER}; }}
QPushButton[kind="danger"] {{ background: rgba(239,68,68,0.12); border: 1px solid rgba(239,68,68,0.45);
                             color: #FCA5A5; }}
QPushButton[kind="danger"]:hover {{ background: rgba(239,68,68,0.22); }}
QPushButton[kind="success"] {{ background: rgba(34,197,94,0.14); border: 1px solid rgba(34,197,94,0.5);
                              color: #86EFAC; }}
QPushButton[kind="success"]:hover {{ background: rgba(34,197,94,0.24); }}

/* sidebar navigation */
QPushButton[nav="true"] {{ text-align: left; padding: 10px 14px; border-radius: 10px;
    background: transparent; border: 1px solid transparent; color: {TEXT2}; font-weight: 600; }}
QPushButton[nav="true"]:hover {{ background: {BG2}; color: {TEXT}; }}
QPushButton[nav="true"]:checked {{ background: rgba(124,92,255,0.16); color: white;
    border: 1px solid rgba(124,92,255,0.35); }}

/* tool buttons */
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 6px; }}
QToolButton:hover {{ background: {BG3}; border-color: {BORDER}; }}
QToolButton:pressed {{ background: {BG4}; }}
QToolButton:checked {{ background: rgba(124,92,255,0.22); border: 1px solid rgba(124,92,255,0.6); }}
QToolButton:disabled {{ background: transparent; }}

/* inputs */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {BG0}; border: 1px solid {BORDER_HI};
    border-radius: 8px; padding: 6px 10px; selection-background-color: {ACCENT}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit[flat="true"] {{ background: transparent; border: 1px solid transparent; font-size: 14px;
                         font-weight: 600; padding: 4px 8px; }}
QLineEdit[flat="true"]:hover {{ border-color: {BORDER}; }}
QLineEdit[flat="true"]:focus {{ border-color: {ACCENT}; background: {BG0}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {BG2}; border: 1px solid {BORDER_HI};
    selection-background-color: {BG4}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 16px; border: none; background: transparent; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {BORDER_HI};
                       background: {BG0}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QSlider::groove:horizontal {{ height: 4px; background: {BG4}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -5px 0;
                             border-radius: 7px; }}

QProgressBar {{ background: {BG0}; border: 1px solid {BORDER}; border-radius: 4px; height: 8px;
               text-align: center; }}
QProgressBar::chunk {{ border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT2}); }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BG4}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #34407A; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BG4}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border-radius: 10px; padding: 6px; margin: 2px 0; color: {TEXT2}; }}
QListWidget::item:hover {{ background: {BG2}; }}
QListWidget::item:selected {{ background: rgba(124,92,255,0.18); color: white;
                             border: 1px solid rgba(124,92,255,0.45); }}

QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 12px; background: {BG1}; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {TEXT2}; padding: 9px 16px; margin-right: 4px;
               border-top-left-radius: 8px; border-top-right-radius: 8px; font-weight: 600; }}
QTabBar::tab:selected {{ color: white; background: {BG1}; border: 1px solid {BORDER}; border-bottom: none; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QDialog {{ background: {BG1}; }}
QMessageBox {{ background: {BG1}; }}
QMenu {{ background: {BG2}; border: 1px solid {BORDER_HI}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {BG4}; }}
QTableWidget {{ background: {BG0}; border: 1px solid {BORDER}; border-radius: 8px; gridline-color: {BORDER}; }}
QHeaderView::section {{ background: {BG2}; color: {TEXT2}; border: none; padding: 6px; font-weight: 600; }}
"""
