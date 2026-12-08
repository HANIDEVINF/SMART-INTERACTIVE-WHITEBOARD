"""Visual identity: colour palette, typography and the global Qt style sheet.

"Paper notebook" style (projected on a whiteboard): off-white paper, navy ink, serif
titles, index cards with a coloured top edge, large text and buttons. Calm, muted colours
(no bright red / orange / yellow) so the projected picture stays readable in class.
"""

# Palette ---------------------------------------------------------------------
BG0 = "#FBF8F1"        # paper (window background)
BG1 = "#FFFFFF"        # bars, panels
BG2 = "#FFFFFF"        # cards
BG3 = "#EEF1F6"        # hover
BG4 = "#DCE3EE"        # pressed / selected
BORDER = "#CFD6E2"     # thin borders
BORDER_HI = "#B5C0D0"  # input borders
TEXT = "#1E2A44"       # navy ink
TEXT2 = "#4A5672"      # secondary text
TEXT3 = "#69738B"      # captions
ACCENT = "#1E2A44"     # navy (primary buttons, selection)
ACCENT_HI = "#2C3C60"  # primary hover
ACCENT2 = "#9DB3D3"    # margin-line blue (secondary)
TEAL = "#2F6B6B"       # index-card edges
OCHRE = "#A8841F"
PLUM = "#5B4A8A"
SLATE = "#5E6B7F"
RULE = "#E4E8EF"       # ruled lines of the paper
SUCCESS = "#2F7A4E"    # status OK
WARNING = "#8A6C17"    # status warning (dark ochre)
DANGER = "#7E3B2C"     # errors: dark brown-red
NEUTRAL = "#9AA3B2"    # status off
CANVAS = "#FFFFFF"
CANVAS_SURROUND = "#EFEBE1"

STATUS_COLORS = {"ok": SUCCESS, "warn": WARNING, "error": DANGER, "off": NEUTRAL}

# Pens: at least two colours and three thicknesses (project requirement).
PEN_COLORS = [
    ("Black", (33, 37, 41)),
    ("Blue", (29, 78, 168)),
    ("Green", (49, 92, 67)),
    ("Purple", (94, 60, 140)),
    ("Brown", (110, 76, 48)),
]
PEN_SIZES = [("Fine", 3), ("Medium", 6), ("Bold", 12)]
ERASER_SIZES = [("Small", 16), ("Medium", 36), ("Large", 72)]

FONT_FAMILY = "'Source Sans 3', 'Segoe UI', Calibri, Arial, sans-serif"
SERIF_FAMILY = "'Source Serif 4', Georgia, Cambria, 'Times New Roman', serif"


def stylesheet() -> str:
    return f"""
* {{ font-family: {FONT_FAMILY}; color: {TEXT}; outline: none; }}
QMainWindow, #Root {{ background: {BG0}; }}
QWidget {{ font-size: 15px; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {BG1}; color: {TEXT}; border: 1px solid {BORDER_HI};
            padding: 6px 9px; font-size: 13px; }}

/* typography */
QLabel[role="h1"] {{ font-family: {SERIF_FAMILY}; font-size: 32px; font-weight: 700; }}
QLabel[role="h2"] {{ font-family: {SERIF_FAMILY}; font-size: 22px; font-weight: 700; }}
QLabel[role="h3"] {{ font-size: 16px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {TEXT2}; }}
QLabel[role="faint"] {{ color: {TEXT3}; font-size: 12px; font-weight: 600; letter-spacing: 1px; }}
QLabel[role="mono"] {{ font-family: Consolas, 'DejaVu Sans Mono', monospace; font-size: 13px; }}

/* surfaces: flat, thin borders, no gradients */
#TopNav {{ background: {BG1}; border-bottom: 1px solid {BORDER}; }}
#TopBar {{ background: {BG1}; border-bottom: 1px solid {BORDER}; }}
#Panel {{ background: {BG1}; border-left: 1px solid {BORDER}; }}
#LeftPanel {{ background: {BG1}; border-right: 1px solid {BORDER}; }}
QFrame[card="true"] {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 2px; }}
QFrame[card="hero"] {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 2px; }}
QFrame[floating="true"] {{ background: {BG1}; border: 1px solid {BORDER_HI}; border-radius: 2px; }}
QFrame[sep="true"] {{ background: {BORDER}; }}

/* buttons: large targets for the hand pointer */
QPushButton {{ background: {BG1}; border: 1px solid {BORDER_HI}; border-radius: 2px;
              padding: 10px 18px; min-height: 26px; font-weight: 600; }}
QPushButton:hover {{ background: {BG3}; border-color: {ACCENT2}; }}
QPushButton:pressed, QPushButton:checked {{ background: {BG4}; border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {TEXT3}; background: {BG0}; border-color: {BORDER}; }}
QPushButton[kind="primary"] {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white; }}
QPushButton[kind="primary"]:hover {{ background: {ACCENT_HI}; }}
QPushButton[kind="primary"]:disabled {{ background: {ACCENT2}; border-color: {ACCENT2}; }}
QPushButton[kind="hero"] {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white;
    font-size: 18px; padding: 16px 28px; }}
QPushButton[kind="hero"]:hover {{ background: {ACCENT_HI}; }}
QPushButton[kind="ghost"] {{ background: transparent; border: 1px solid transparent; }}
QPushButton[kind="ghost"]:hover {{ background: {BG3}; border-color: {BORDER}; }}
QPushButton[kind="danger"] {{ color: {DANGER}; }}
QPushButton[kind="danger"]:hover {{ background: #F4ECE9; border-color: {DANGER}; }}
QPushButton[kind="success"] {{ color: {SUCCESS}; border-color: {ACCENT2}; }}


/* top navigation */
QPushButton[nav="true"] {{ background: transparent; border: none; border-bottom: 3px solid transparent;
    border-radius: 0; padding: 12px 16px; color: {TEXT2}; font-weight: 600; }}
QPushButton[nav="true"]:hover {{ color: {TEXT}; background: {BG3}; }}
QPushButton[nav="true"]:checked {{ color: {ACCENT}; border-bottom: 3px solid {ACCENT}; background: transparent; }}

/* tool buttons (toolbars) */
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 2px; padding: 6px; }}
QToolButton:hover {{ background: {BG3}; border-color: {BORDER}; }}
QToolButton:pressed {{ background: {BG4}; }}
QToolButton:checked {{ background: {BG4}; border: 1px solid {ACCENT}; }}
QToolButton:disabled {{ background: transparent; }}

/* inputs */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {BG1}; border: 1px solid {BORDER_HI};
    border-radius: 4px; padding: 7px 10px; selection-background-color: {BG4}; selection-color: {TEXT}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit[flat="true"] {{ background: transparent; border: 1px solid transparent; font-size: 15px;
                         font-weight: 600; padding: 4px 8px; }}
QLineEdit[flat="true"]:hover {{ border-color: {BORDER}; }}
QLineEdit[flat="true"]:focus {{ border-color: {ACCENT}; background: {BG1}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {BG1}; border: 1px solid {BORDER_HI};
    selection-background-color: {BG4}; selection-color: {TEXT}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 16px; border: none; background: transparent; }}

QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 20px; height: 20px; border-radius: 3px; border: 1px solid {BORDER_HI};
                       background: {BG1}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {BG1}; border: 2px solid {ACCENT}; width: 16px; height: 16px;
                             margin: -8px 0; border-radius: 10px; }}

QProgressBar {{ background: {BG0}; border: 1px solid {BORDER}; border-radius: 3px; height: 8px;
               text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_HI}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_HI}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border-radius: 4px; padding: 6px; margin: 2px 0; color: {TEXT2}; }}
QListWidget::item:hover {{ background: {BG3}; }}
QListWidget::item:selected {{ background: {BG4}; color: {TEXT}; border: 1px solid {ACCENT}; }}

QTabWidget::pane {{ border: 1px solid {BORDER}; background: {BG1}; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {TEXT2}; padding: 10px 18px; margin-right: 2px;
               font-weight: 600; border-bottom: 3px solid transparent; }}
QTabBar::tab:selected {{ color: {ACCENT}; border-bottom: 3px solid {ACCENT}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QDialog {{ background: {BG0}; }}
QMessageBox {{ background: {BG1}; }}
QMenu {{ background: {BG1}; border: 1px solid {BORDER_HI}; padding: 4px; }}
QMenu::item {{ padding: 8px 18px; }}
QMenu::item:selected {{ background: {BG4}; }}
QTableWidget {{ background: {BG1}; border: 1px solid {BORDER}; gridline-color: {BORDER}; }}
QHeaderView::section {{ background: {BG0}; color: {TEXT2}; border: none; padding: 6px; font-weight: 600; }}
"""
