"""Small camera window shown on every screen (bottom-right corner), so the presenter sees
how the camera sees the hand while using any page: the picture, the 21 hand points, the
pointer and the gesture in progress. F8 shows / hides it. It never takes mouse clicks.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen

from . import theme
from .widgets import VideoView

# MediaPipe hand skeleton: pairs of point numbers joined by a line
BONES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
         (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20))
FINGER_LETTERS = "TIMRP"          # thumb, index, middle, ring, pinky


class MiniCamera(VideoView):
    WIDTH = 260
    FPS = 15                       # enough to see the hand, cheap for the interface

    def __init__(self, parent):
        super().__init__(parent, radius=10, placeholder="Camera off")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.result = None
        self.corners = None
        self._last = 0.0
        self.setFixedSize(self.WIDTH, round(self.WIDTH * 9 / 16))

    def show_frame(self, frame, res):
        now = time.monotonic()
        if not self.isVisible() or now - self._last < 1.0 / self.FPS:
            return
        self._last = now
        h = round(self.WIDTH * frame.shape[0] / frame.shape[1])
        if h != self.height():
            self.setFixedSize(self.WIDTH, h)
            self.place()
        self.result = res
        self.set_frame(frame)

    def place(self, margin=14):
        """Bottom-right corner of the window."""
        p = self.parentWidget()
        self.move(p.width() - self.width() - margin, p.height() - self.height() - margin)

    def paint_overlay(self, p, r):
        p.setPen(QPen(QColor(theme.ACCENT), 2))           # frame around the picture
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), self.radius, self.radius)
        if self.corners is not None:                        # calibrated board
            p.setPen(QPen(QColor(theme.ACCENT2), 1.2))
            pts = [self.to_widget(*c) for c in self.corners]
            for i in range(4):
                p.drawLine(pts[i], pts[(i + 1) % 4])
        res = self.result
        if res is None:
            return
        if res.landmarks is not None:                       # the hand as the model sees it
            pts = [self.to_widget(float(x), float(y)) for x, y in res.landmarks[:, :2]]
            p.setPen(QPen(QColor(255, 255, 255, 200), 1.5))
            for a, b in BONES:
                p.drawLine(pts[a], pts[b])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.TEAL))
            for q in pts:
                p.drawEllipse(q, 2.2, 2.2)
        if res.point is not None:                           # the pointer (index tip, filtered)
            col = QColor(theme.SUCCESS if res.status == "tracking" else theme.WARNING)
            p.setPen(QPen(QColor("white"), 1.5))
            p.setBrush(col)
            p.drawEllipse(self.to_widget(*res.point), 4.5, 4.5)
        g = res.gesture
        if g is None:
            return
        text = g.label() or (" ".join(FINGER_LETTERS[i] for i, up in enumerate(g.fingers) if up)
                             if g.fingers else "")
        if text:
            f = QFont(self.font())
            f.setPointSizeF(8.5)
            f.setBold(True)
            p.setFont(f)
            w = p.fontMetrics().horizontalAdvance(text) + 14
            box = QRectF(6, 6, w, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(42, 45, 43, 200))
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor("white"))
            p.drawText(box, Qt.AlignCenter, text)
