"""Global hand-pointer overlay.

A transparent widget on top of every screen that draws the position of the
presenter's hand (mapped through the calibration) and click feedback.
It never receives mouse events.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import theme


class HandOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.pos: QPointF | None = None
        self.status = "none"
        self.hint = {"color": QColor(theme.ACCENT), "radius": 7, "active": False, "label": ""}
        self.ripples: list[tuple[QPointF, str, float]] = []
        self.gesture = ""                 # hand gesture in progress ("Zoom ×1.4", "Next 60%")
        self._timer = QTimer(self, interval=16, timeout=self._anim)

    def set_pointer(self, pos: QPointF | None, status="tracking", hint=None):
        old = self.pos
        self.pos, self.status = pos, status
        if hint:
            self.hint = hint
        self._repaint_around(old)
        self._repaint_around(pos)

    def set_gesture(self, text: str):
        if text != self.gesture:
            self.gesture = text
            self._repaint_around(self.pos)

    # Everything the cursor draws must lie inside this box around it, otherwise the part
    # outside is never erased and stays on the screen as black marks (the label next to the
    # cursor is up to ~200 px wide and can be drawn on its left or right side).
    PAINT_HALF_W, PAINT_HALF_H = 320, 110

    def _repaint_around(self, p):
        if p is not None:
            w, h = self.PAINT_HALF_W, self.PAINT_HALF_H
            self.update(QRectF(p.x() - w, p.y() - h, 2 * w, 2 * h).toAlignedRect())

    def ripple(self, pos: QPointF, button: str):
        self.ripples.append((QPointF(pos), button, time.time()))
        self._timer.start()

    def _anim(self):
        now = time.time()
        self.ripples = [r for r in self.ripples if now - r[2] < 0.5]
        if not self.ripples:
            self._timer.stop()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        now = time.time()
        for pos, btn, t in self.ripples:
            k = (now - t) / 0.5
            col = QColor(theme.SUCCESS if btn == "left" else theme.WARNING)
            col.setAlphaF(max(0.0, 0.9 * (1 - k)))
            p.setPen(QPen(col, 3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(pos, 10 + 36 * k, 10 + 36 * k)
        if self.pos is None:
            return
        c = self.pos
        h = self.hint
        col = QColor(h.get("color", QColor(theme.ACCENT)))
        lost = self.status == "lost"
        r = float(h.get("radius", 7))
        # outer ring
        ring = QColor(col)
        ring.setAlpha(110 if lost else 200)
        p.setPen(QPen(ring, 2.5, Qt.DashLine if lost else Qt.SolidLine))
        halo = QColor(col)
        halo.setAlpha(40)
        p.setBrush(halo)
        p.drawEllipse(c, r + 14, r + 14)
        # inner dot
        p.setPen(QPen(QColor("white"), 2))
        inner = QColor(col)
        if not h.get("active"):
            inner.setAlpha(170)
        p.setBrush(inner)
        p.drawEllipse(c, max(4.0, r), max(4.0, r))
        if h.get("active"):
            p.setPen(QPen(QColor(theme.SUCCESS), 2))
            p.setBrush(Qt.NoBrush)
            pulse = 4 * (1 + (now * 3 % 1))
            p.drawEllipse(c, r + 18 + pulse, r + 18 + pulse)
        text = h.get("label", "")
        if lost:
            text = "Tracking lost…"
        if self.gesture:                                   # hand gesture in progress, above the cursor
            f = QFont(self.font())
            f.setPointSizeF(10)
            f.setBold(True)
            p.setFont(f)
            gw = min(p.fontMetrics().horizontalAdvance(self.gesture) + 22, 2 * self.PAINT_HALF_W - 20)
            box = QRectF(c.x() - gw / 2, c.y() - r - 56, gw, 26)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(box, 8, 8)
            p.setPen(QColor("white"))
            p.drawText(box, Qt.AlignCenter, self.gesture)
        if text:
            f = QFont(self.font())
            f.setPointSizeF(9)
            f.setBold(True)
            p.setFont(f)
            fm = p.fontMetrics()
            w = min(fm.horizontalAdvance(text) + 18, self.PAINT_HALF_W - r - 30)
            box = QRectF(c.x() + r + 18, c.y() + r + 6, w, 22)
            if box.right() > self.width():
                box.moveRight(c.x() - r - 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(42, 45, 43, 215))       # charcoal label behind the cursor
            p.drawRoundedRect(box, 7, 7)
            p.setPen(QColor("white"))
            p.drawText(box, Qt.AlignCenter, text)
