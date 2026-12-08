"""Built-in demonstration lesson.

Generates a short teaching sequence (PNG slides) the first time it is needed,
so the application can show a coherent lesson during the demonstration:
menu -> lesson slides -> annotation on the board -> navigation with the remote.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF

from core.settings import ASSETS_DIR

LESSON_DIR = os.path.join(ASSETS_DIR, "lesson_v5")      # v5: hand-only detection slide (old caches ignored)
LESSON_TITLE = "How a Smart Board works"
W, H = 1920, 1080
INK = QColor("#111827")
MUTED = QColor("#4B5563")
# calm classroom palette (no bright red / orange / yellow)
PRIMARY = QColor("#1E2A44")     # navy ink
TEAL = QColor("#2F6B6B")
SAGE = QColor("#5B4A8A")        # plum
OCHRE = QColor("#7A5C22")
PAPER = QColor("#FBF8F1")

NOTES = {
    1: "Introduction: what the system does and what the students will learn.",
    2: "Hardware setup: fixed camera, projector, board and a two-button remote.",
    3: "Calibration: the 4 corners give a homography from image to board coordinates.",
    4: "Pointer detection pipeline (index fingertip), step by step.",
    5: "Remote control: the two buttons become left / right clicks at the pointer.",
    6: "Exercise: annotate this slide on the board (Annotate button).",
}


def _font(size, weight=QFont.Normal, serif=False):
    f = QFont("Georgia" if serif else "Segoe UI")
    f.setStyleHint(QFont.Serif if serif else QFont.SansSerif)
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


def _frame(p: QPainter, n: int, title: str, kicker: str):
    p.fillRect(0, 0, W, H, PAPER)
    p.fillRect(0, 0, W, 10, PRIMARY)
    p.setPen(PRIMARY)
    p.setFont(_font(26, QFont.Bold))
    p.drawText(QRectF(120, 90, 1400, 40), Qt.AlignLeft, kicker.upper())
    p.setPen(PRIMARY)
    p.setFont(_font(64, QFont.Bold, serif=True))
    p.drawText(QRectF(120, 135, 1680, 90), Qt.AlignLeft, title)
    p.setPen(MUTED)
    p.setFont(_font(24))
    p.drawText(QRectF(120, H - 80, 900, 40), Qt.AlignLeft, "Smart Interactive Whiteboard  ·  " + LESSON_TITLE)
    p.drawText(QRectF(W - 420, H - 80, 300, 40), Qt.AlignRight, f"{n} / 6")


def _box(p, r: QRectF, text, color, sub=None):
    p.setPen(QPen(color, 3))
    c = QColor(color)
    c.setAlpha(28)
    p.setBrush(c)
    p.drawRoundedRect(r, 22, 22)
    p.setPen(INK)
    p.setFont(_font(30, QFont.DemiBold))
    if sub:
        p.drawText(r.adjusted(10, 18, -10, -r.height() / 2), Qt.AlignHCenter | Qt.AlignBottom, text)
        p.setPen(MUTED)
        p.setFont(_font(22))
        p.drawText(r.adjusted(14, r.height() / 2 + 6, -14, -10), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, sub)
    else:
        p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, text)


def _arrow(p, a: QPointF, b: QPointF, color=MUTED, w=4):
    p.setPen(QPen(color, w, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(a, b)
    d = b - a
    ln = max(1e-6, (d.x() ** 2 + d.y() ** 2) ** 0.5)
    u = QPointF(d.x() / ln, d.y() / ln)
    nrm = QPointF(-u.y(), u.x())
    p.setBrush(color)
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([b, b - u * 22 + nrm * 12, b - u * 22 - nrm * 12]))


def _bullets(p, x, y, items, size=32, gap=62, width=1600):
    p.setFont(_font(size))
    for i, t in enumerate(items):
        p.setPen(Qt.NoPen)
        p.setBrush(PRIMARY)
        p.drawEllipse(QPointF(x + 8, y + i * gap + size * 0.62), 7, 7)
        p.setPen(INK)
        p.drawText(QRectF(x + 34, y + i * gap, width, gap), Qt.AlignLeft | Qt.TextWordWrap, t)


def _slide1(p):
    p.fillRect(0, 0, W, H, PAPER)
    p.fillRect(0, 0, W, 10, PRIMARY)
    p.fillRect(QRectF(160, 300, 220, 8), PRIMARY)
    p.setPen(PRIMARY)
    p.setFont(_font(30, QFont.Bold))
    p.drawText(QRectF(160, 330, 1600, 50), Qt.AlignLeft, "LESSON · COMPUTER VISION")
    p.setPen(PRIMARY)
    p.setFont(_font(96, QFont.Bold, serif=True))
    p.drawText(QRectF(160, 390, 1600, 260), Qt.AlignLeft | Qt.TextWordWrap,
               "How a camera turns a board\ninto an interactive surface")
    p.setPen(MUTED)
    p.setFont(_font(34))
    p.drawText(QRectF(160, 690, 1600, 60), Qt.AlignLeft,
               "Calibration  ·  Pointer detection  ·  Remote control  ·  Drawing")
    p.setFont(_font(24))
    p.drawText(QRectF(160, H - 110, 1000, 40), Qt.AlignLeft, "Press Next (left click) to continue")


def _slide2(p):
    _frame(p, 2, "The hardware setup", "1 · System")
    board = QRectF(700, 300, 760, 440)
    p.setPen(QPen(INK, 6))
    p.setBrush(QColor("white"))
    p.drawRoundedRect(board, 12, 12)
    p.setPen(MUTED)
    p.setFont(_font(28, QFont.DemiBold))
    p.drawText(board, Qt.AlignCenter, "Whiteboard\n(projected interface)")
    _box(p, QRectF(200, 330, 300, 140), "Camera", PRIMARY, "fixed, sees the board")
    _box(p, QRectF(200, 560, 300, 140), "Projector", TEAL, "shows the app")
    _box(p, QRectF(1560, 450, 260, 150), "Remote", SAGE, "Previous · Next")
    _arrow(p, QPointF(500, 400), QPointF(690, 420), PRIMARY)
    _arrow(p, QPointF(500, 630), QPointF(690, 600), TEAL)
    _arrow(p, QPointF(1555, 525), QPointF(1470, 525), SAGE)
    p.setPen(MUTED)
    p.setFont(_font(28))
    p.drawText(QRectF(120, 820, 1680, 100), Qt.AlignLeft | Qt.TextWordWrap,
               "The presenter points at the board with the hand holding the remote. "
               "The camera follows the hand; the remote buttons click where the hand points.")


def _slide3(p):
    _frame(p, 3, "Calibration: from image to board", "2 · Geometry")
    quad = QPolygonF([QPointF(220, 360), QPointF(780, 330), QPointF(820, 760), QPointF(180, 720)])
    p.setPen(QPen(PRIMARY, 5))
    p.setBrush(QColor(49, 92, 67, 30))
    p.drawPolygon(quad)
    cols = [PRIMARY, TEAL, SAGE, OCHRE]
    for i, pt in enumerate(quad):
        p.setPen(QPen(QColor("white"), 4))
        p.setBrush(cols[i])
        p.drawEllipse(pt, 18, 18)
    p.setPen(MUTED)
    p.setFont(_font(26, QFont.DemiBold))
    p.drawText(QRectF(180, 790, 640, 40), Qt.AlignCenter, "Camera image (perspective)")
    rect = QRectF(1100, 360, 620, 380)
    p.setPen(QPen(INK, 5))
    p.setBrush(QColor("white"))
    p.drawRect(rect)
    for i, pt in enumerate([rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft()]):
        p.setPen(QPen(QColor("white"), 4))
        p.setBrush(cols[i])
        p.drawEllipse(pt, 18, 18)
    p.setPen(MUTED)
    p.drawText(QRectF(1100, 790, 620, 40), Qt.AlignCenter, "Board frame (origin top-left)")
    _arrow(p, QPointF(870, 550), QPointF(1060, 550), INK, 6)
    p.setPen(INK)
    p.setFont(_font(40, QFont.Bold))
    p.drawText(QRectF(860, 470, 220, 60), Qt.AlignCenter, "H")
    p.setFont(_font(28))
    p.drawText(QRectF(120, 880, 1700, 60), Qt.AlignLeft,
               "[u v 1]ᵀ ~ H · [x y 1]ᵀ   —   4 corners → 8 equations → H by DLT (SVD)")


def _slide4(p):
    _frame(p, 4, "Finding the fingertip in the image", "3 · Detection")
    steps = [("Resize", "picture to 640 px"), ("Hand model", "21 points (MediaPipe)"),
             ("Index tip", "landmark 8"), ("Board only", "tip inside the 4 corners"),
             ("Jump gate", "refuse a 1-frame jump"), ("Smoothing", "One-Euro filter")]
    x, y, w, h, gap = 120, 360, 255, 200, 34
    for i, (t, s) in enumerate(steps):
        r = QRectF(x + i * (w + gap), y, w, h)
        _box(p, r, t, [PRIMARY, TEAL, TEAL, SAGE, SAGE, OCHRE][i], s)
        if i < len(steps) - 1:
            _arrow(p, QPointF(r.right() + 4, y + h / 2), QPointF(r.right() + gap - 4, y + h / 2), MUTED, 3)
    _bullets(p, 130, 640, [
        "A hand model is used: skin colour is unreliable under projector light.",
        "Several hands: keep the one closest to the last pointer position.",
        "Missed for a few frames: the last position is held (no flicker).",
    ], size=30, gap=58)


def _slide5(p):
    _frame(p, 5, "Two buttons, two clicks", "4 · Interaction")
    _box(p, QRectF(220, 360, 620, 260), "Next  →  Left click", SAGE,
         "select a menu item · next slide · start / stop drawing")
    _box(p, QRectF(1080, 360, 620, 260), "Previous  →  Right click", OCHRE,
         "go back · previous slide · undo / lift the pen")
    p.setPen(MUTED)
    p.setFont(_font(28))
    p.drawText(QRectF(120, 700, 1700, 160), Qt.AlignLeft | Qt.TextWordWrap,
               "The remote behaves like a keyboard (HID): each button sends a key code "
               "(often Page Down / Page Up). The application reads the code and clicks "
               "at the position of the hand on the board.")


def _slide6(p):
    _frame(p, 6, "Exercise — annotate this slide", "5 · Practice")
    _bullets(p, 130, 300, [
        "Circle the four corners of the board in the drawing below.",
        "Draw an arrow from the camera image to the board frame.",
        "Write the number of equations needed to compute H.",
    ], size=32, gap=64)
    quad = QPolygonF([QPointF(300, 600), QPointF(800, 570), QPointF(840, 930), QPointF(260, 900)])
    p.setPen(QPen(MUTED, 4, Qt.DashLine))
    p.setBrush(Qt.NoBrush)
    p.drawPolygon(quad)
    p.drawRect(QRectF(1150, 590, 520, 320))
    p.setFont(_font(24))
    p.drawText(QRectF(260, 940, 600, 40), Qt.AlignCenter, "image")
    p.drawText(QRectF(1150, 920, 520, 40), Qt.AlignCenter, "board")


SLIDES = [_slide1, _slide2, _slide3, _slide4, _slide5, _slide6]


def ensure_lesson() -> list[str]:
    """Create the slides if missing and return their paths."""
    os.makedirs(LESSON_DIR, exist_ok=True)
    paths = []
    for i, fn in enumerate(SLIDES, start=1):
        path = os.path.join(LESSON_DIR, f"slide_{i:02d}.png")
        if not os.path.exists(path):
            img = QImage(W, H, QImage.Format_RGB32)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.TextAntialiasing)
            fn(p)
            p.end()
            img.save(path)
        paths.append(path)
    return paths
