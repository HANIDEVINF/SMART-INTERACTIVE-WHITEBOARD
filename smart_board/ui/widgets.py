"""Reusable interface components (buttons, cards, status panel, toasts ...)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt,
                            QTimer, Signal)
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

from . import icons, theme


# ---------------------------------------------------------------------------
def label(text="", role=None, wrap=False) -> QLabel:
    lb = QLabel(text)
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    return lb


def hsep() -> QFrame:
    f = QFrame()
    f.setProperty("sep", True)
    f.setFixedHeight(1)
    return f


def vsep(h=24) -> QFrame:
    f = QFrame()
    f.setProperty("sep", True)
    f.setFixedSize(1, h)
    return f


def shadow(widget, blur=28, y=8, alpha=110):
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, y)
    eff.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(eff)
    return eff


def button(text, icon_name=None, kind=None, tip=None, icon_color="#FFFFFF") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if icon_name:
        b.setIcon(icons.icon(icon_name, icon_color))
        b.setIconSize(QSize(18, 18))
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class IconButton(QToolButton):
    """Square icon button with tooltip (used in every toolbar)."""

    def __init__(self, icon_name, tip, size=40, icon_size=20, checkable=False,
                 color=theme.TEXT2, parent=None):
        super().__init__(parent)
        self._name = icon_name
        self.setIcon(icons.icon(icon_name, color, "#FFFFFF", size=icon_size))
        self.setIconSize(QSize(icon_size, icon_size))
        self.setFixedSize(size, size)
        self.setToolTip(tip)
        self.setCheckable(checkable)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoRaise(True)

    def set_icon_name(self, name, color=theme.TEXT2):
        self._name = name
        self.setIcon(icons.icon(name, color, "#FFFFFF", size=self.iconSize().width()))


class Card(QFrame):
    clicked = Signal()

    def __init__(self, kind="true", parent=None, clickable=False):
        super().__init__(parent)
        self.setProperty("card", kind)
        self._clickable = clickable
        if clickable:
            self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if self._clickable and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class IconBadge(QLabel):
    """Icon in a tinted rounded square (quick-access cards)."""

    def __init__(self, icon_name, color, size=44):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        c = QColor(color)
        self.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},0.16);"
                           f"border: 1px solid rgba({c.red()},{c.green()},{c.blue()},0.35);"
                           f"border-radius: {size // 3}px;")
        self.setPixmap(icons.pixmap(icon_name, int(size * 0.5), color))


class QuickCard(Card):
    """Dashboard quick-access card: badge, title, description, arrow."""

    def __init__(self, icon_name, color, title, desc, tip):
        super().__init__(clickable=True)
        self.setToolTip(tip)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 18)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(IconBadge(icon_name, color))
        top.addStretch()
        self.arrow = QLabel()
        self.arrow.setPixmap(icons.pixmap("arrow-right", 18, theme.TEXT3))
        top.addWidget(self.arrow, 0, Qt.AlignTop)
        lay.addLayout(top)
        lay.addStretch()
        lay.addWidget(label(title, "h3"))
        lay.addWidget(label(desc, "muted", wrap=True))

    def enterEvent(self, e):
        self.setStyleSheet(f"QFrame[card='true']{{background:{theme.BG3}; border-color:{theme.BORDER_HI};}}")
        self.arrow.setPixmap(icons.pixmap("arrow-right", 18, theme.ACCENT_HI))
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.setStyleSheet("")
        self.arrow.setPixmap(icons.pixmap("arrow-right", 18, theme.TEXT3))
        super().leaveEvent(e)


# ---------------------------------------------------------------------------
class StatusDot(QWidget):
    """Coloured status light with a soft halo."""

    def __init__(self, size=10):
        super().__init__()
        self._color = QColor(theme.NEUTRAL)
        self.setFixedSize(size + 8, size + 8)
        self._s = size

    def set_level(self, level):
        self._color = QColor(theme.STATUS_COLORS.get(level, theme.NEUTRAL))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self._color)
        halo = QColor(c)
        halo.setAlpha(60)
        r = self.rect()
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(r.adjusted(1, 1, -1, -1))
        p.setBrush(c)
        m = (r.width() - self._s) / 2
        p.drawEllipse(QRectF(m, m, self._s, self._s))


class StatusRow(QWidget):
    def __init__(self, icon_name, title, compact=False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, 16, theme.TEXT3))
        lay.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = label(title)
        self.title.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
        self.value = label("—")
        self.value.setStyleSheet("font-size:13px; font-weight:600;")
        col.addWidget(self.title)
        col.addWidget(self.value)
        lay.addLayout(col, 1)
        self.dot = StatusDot(8)
        lay.addWidget(self.dot)

    def set(self, level, text, detail=""):
        self.dot.set_level(level)
        self.value.setText(text)
        self.setToolTip(f"{self.title.text()}: {text}" + (f"\n{detail}" if detail else ""))


class StatusPanel(QFrame):
    """Compact system-status panel (camera, hand, calibration, remote, mode)."""

    def __init__(self, ctrl, title=True):
        super().__init__()
        self.ctrl = ctrl
        self.setProperty("card", "true")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        if title:
            lay.addWidget(label("SYSTEM STATUS", "faint"))
            lay.addSpacing(4)
        self.rows = {
            "camera": StatusRow("camera", "Camera"),
            "hand": StatusRow("hand", "Hand / pointer"),
            "calib": StatusRow("target", "Calibration"),
            "remote": StatusRow("remote", "Remote"),
        }
        for r in self.rows.values():
            lay.addWidget(r)
        lay.addSpacing(4)
        lay.addWidget(hsep())
        lay.addSpacing(4)
        self.mode = label("")
        self.mode.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
        self.mode.setWordWrap(True)
        lay.addWidget(self.mode)
        ctrl.statusChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        c = self.ctrl
        self.rows["camera"].set(*c.status_camera())
        self.rows["hand"].set(*c.status_hand())
        self.rows["calib"].set(*c.status_calibration())
        self.rows["remote"].set(*c.status_remote())
        self.mode.setText(f"Mode: <b style='color:{theme.TEXT}'>{c.mode_text}</b>")


class StatusChips(QWidget):
    """Horizontal dots-only status for top bars (tooltips give the details)."""

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.items = {}
        for key, ic, name in (("camera", "camera", "Camera"), ("hand", "hand", "Hand"),
                              ("calib", "target", "Calibration"), ("remote", "remote", "Remote")):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(8, 4, 8, 4)
            h.setSpacing(4)
            icl = QLabel()
            icl.setPixmap(icons.pixmap(ic, 15, theme.TEXT2))
            dot = StatusDot(7)
            h.addWidget(icl)
            h.addWidget(dot)
            w.setStyleSheet(f"background:{theme.BG2}; border-radius:8px;")
            lay.addWidget(w)
            self.items[key] = (w, dot, name)
        ctrl.statusChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        c = self.ctrl
        for key, st in (("camera", c.status_camera()), ("hand", c.status_hand()),
                        ("calib", c.status_calibration()), ("remote", c.status_remote())):
            w, dot, name = self.items[key]
            dot.set_level(st[0])
            w.setToolTip(f"{name}: {st[1]}" + (f"\n{st[2]}" if st[2] else ""))


# ---------------------------------------------------------------------------
class Toast(QFrame):
    """Transient notification shown at the bottom of the window."""

    COLORS = {"info": theme.ACCENT2, "success": theme.SUCCESS, "warning": theme.WARNING,
              "error": theme.DANGER}
    ICONS = {"info": "info", "success": "check-circle", "warning": "alert", "error": "alert"}

    def __init__(self, parent):
        super().__init__(parent)
        self.setProperty("floating", True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 18, 10)
        lay.setSpacing(10)
        self.ic = QLabel()
        self.text = QLabel()
        self.text.setStyleSheet("font-weight:600;")
        lay.addWidget(self.ic)
        lay.addWidget(self.text)
        self._op = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._op)
        self._anim = QPropertyAnimation(self._op, b"opacity", self)
        self._timer = QTimer(self, singleShot=True, timeout=self._fade_out)
        self.hide()

    def show_message(self, text, kind="info", ms=2600):
        self.ic.setPixmap(icons.pixmap(self.ICONS[kind], 18, self.COLORS[kind]))
        self.text.setText(text)
        self.adjustSize()
        p = self.parentWidget()
        self.move((p.width() - self.width()) // 2, 74)
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setDuration(160)
        self._anim.setStartValue(self._op.opacity() if self.isVisible() else 0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._timer.start(ms)

    def _fade_out(self):
        self._anim.stop()
        self._anim.setDuration(350)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self._hide_once)
        self._anim.start()

    def _hide_once(self):
        try:
            self._anim.finished.disconnect(self._hide_once)
        except RuntimeError:
            pass
        if self._op.opacity() < 0.05:
            self.hide()


class ConfirmDialog(QDialog):
    """Styled confirmation dialog for important / destructive actions."""

    def __init__(self, parent, title, text, ok="Confirm", kind="danger", icon_name="alert"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        color = theme.DANGER if kind == "danger" else theme.ACCENT
        head.addWidget(IconBadge(icon_name, color, 40))
        head.addSpacing(6)
        t = label(title, "h2")
        head.addWidget(t, 1)
        lay.addLayout(head)
        lay.addWidget(label(text, "muted", wrap=True))
        lay.addSpacing(6)
        row = QHBoxLayout()
        row.addStretch()
        cancel = button("Cancel", kind="ghost")
        cancel.clicked.connect(self.reject)
        okb = button(ok, kind=kind if kind == "danger" else "primary")
        okb.clicked.connect(self.accept)
        okb.setDefault(True)
        row.addWidget(cancel)
        row.addWidget(okb)
        lay.addLayout(row)

    @staticmethod
    def ask(parent, title, text, ok="Confirm", kind="danger", icon_name="alert") -> bool:
        return ConfirmDialog(parent, title, text, ok, kind, icon_name).exec() == QDialog.Accepted


# ---------------------------------------------------------------------------
def bgr_to_qimage(frame: np.ndarray) -> QImage:
    """Convert an OpenCV BGR frame to a QImage (copy, safe across threads)."""
    h, w = frame.shape[:2]
    rgb = np.ascontiguousarray(frame[:, :, ::-1])
    return QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class VideoView(QWidget):
    """Displays camera frames letter-boxed in the widget with rounded corners.

    Subclasses draw overlays in image coordinates via ``paint_overlay`` using
    the transform returned by ``image_rect``.
    """

    def __init__(self, parent=None, radius=12, placeholder="Camera is off"):
        super().__init__(parent)
        self.qimage: QImage | None = None
        self.img_size = (640, 480)
        self.radius = radius
        self.placeholder = placeholder
        self.setMinimumSize(160, 100)

    def set_frame(self, frame: np.ndarray):
        self.qimage = bgr_to_qimage(frame)
        self.img_size = (frame.shape[1], frame.shape[0])
        self.update()

    def clear(self):
        self.qimage = None
        self.update()

    def image_rect(self) -> QRectF:
        w, h = self.img_size
        s = min(self.width() / w, self.height() / h)
        dw, dh = w * s, h * s
        return QRectF((self.width() - dw) / 2, (self.height() - dh) / 2, dw, dh)

    def to_widget(self, x, y) -> QPointF:
        r = self.image_rect()
        return QPointF(r.x() + x * r.width() / self.img_size[0], r.y() + y * r.height() / self.img_size[1])

    def to_image(self, pos) -> tuple[float, float]:
        r = self.image_rect()
        return ((pos.x() - r.x()) * self.img_size[0] / r.width(),
                (pos.y() - r.y()) * self.img_size[1] / r.height())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor("#070B18"))
        if self.qimage is None:
            p.setPen(QColor(theme.TEXT3))
            pm = icons.pixmap("camera", 34, theme.TEXT3)
            p.drawPixmap(int(self.width() / 2 - 17), int(self.height() / 2 - 34), pm)
            f = QFont(p.font())
            f.setPointSizeF(10.5)
            p.setFont(f)
            p.drawText(QRectF(0, self.height() / 2 + 8, self.width(), 24), Qt.AlignCenter, self.placeholder)
            return
        r = self.image_rect()
        p.drawImage(r, self.qimage)
        self.paint_overlay(p, r)

    def paint_overlay(self, p: QPainter, r: QRectF):
        pass
