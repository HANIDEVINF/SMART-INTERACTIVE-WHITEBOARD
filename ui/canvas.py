"""Whiteboard canvas widget.

Displays the ``core.drawing.Document`` (images + hand-rasterised ink) with
zoom / pan, and turns mouse, hand-pointer and remote events into drawing,
selection and zoom operations.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from core.drawing import Document, ImageItem
from . import theme

TOOLS = ("pointer", "pen", "eraser", "image", "select", "zoom")
TOOL_NAMES = {"pointer": "Pointer", "pen": "Pen", "eraser": "Eraser", "image": "Image",
              "select": "Selection", "zoom": "Zoom"}


class CanvasWidget(QWidget):
    historyChanged = Signal()
    zoomChanged = Signal(float)
    pointerMoved = Signal(object)          # doc (x, y) or None
    modeChanged = Signal(str)
    requestImage = Signal(float, float)    # image tool: doc position
    selectionChanged = Signal(object)

    MIN_ZOOM, MAX_ZOOM = 0.25, 6.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(320, 200)
        self.setProperty("acceptsRemote", True)
        self.doc = Document(1920, 1080)
        self._ink_img = self._make_ink_image()
        self.tool = "pen"
        self.color = theme.PEN_COLORS[0][1]
        self.pen_size = theme.PEN_SIZES[1][1]
        self.eraser_size = theme.ERASER_SIZES[1][1]
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.show_grid = False
        self._images: dict[str, QImage] = {}
        self.selected: ImageItem | None = None
        self._drag = None                      # active mouse drag
        self._mouse_doc: QPointF | None = None
        self._hand_doc: QPointF | None = None
        self._hand_widget: QPointF | None = None   # last hand position (widget pixels)
        self.hand_drawing = False
        self._finger_drawing = False         # the line was started by the finger (not the remote)
        self.pen_down = False                # "Pen down" button: the hand writes whenever it is on the board
        self._hand_last_seen = 0.0
        self._trail: list[tuple[QPointF, float]] = []
        self._space = False
        self._trail_timer = QTimer(self, interval=40, timeout=self._decay_trail)

    # ------------------------------------------------------------------ setup
    def _make_ink_image(self):
        a = self.doc.ink.rgba
        # the QImage shares the NumPy buffer: ink drawn in NumPy shows at once
        return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format_RGBA8888)

    def set_document(self, doc: Document):
        self.doc = doc
        self._ink_img = self._make_ink_image()
        self.selected = None
        self.hand_drawing = False
        self.historyChanged.emit()
        self.update()

    def set_tool(self, tool):
        if self.doc.drawing:
            self.doc.end_stroke()
            self.historyChanged.emit()
        self.hand_drawing = False
        if tool not in ("pen", "eraser"):
            self.pen_down = False
        self.tool = tool
        if tool != "select":
            self.selected = None
            self.selectionChanged.emit(None)
        self.setCursor({"pen": Qt.CrossCursor, "eraser": Qt.CrossCursor, "zoom": Qt.PointingHandCursor,
                        "image": Qt.PointingHandCursor, "select": Qt.ArrowCursor}.get(tool, Qt.ArrowCursor))
        self.modeChanged.emit(self.mode_text())
        self.update()

    def mode_text(self, source=None):
        t = TOOL_NAMES[self.tool]
        if self.tool in ("pen", "eraser") and self.hand_drawing:
            return f"{t} · drawing with hand"
        return t

    # -------------------------------------------------------------- transform
    def _scale(self):
        m = 28
        base = min((self.width() - 2 * m) / self.doc.width, (self.height() - 2 * m) / self.doc.height)
        return max(0.05, base) * self.zoom

    def _origin(self):
        s = self._scale()
        return QPointF(self.width() / 2 - self.doc.width * s / 2 + self.pan.x(),
                       self.height() / 2 - self.doc.height * s / 2 + self.pan.y())

    def to_doc(self, pos) -> QPointF:
        o, s = self._origin(), self._scale()
        return QPointF((pos.x() - o.x()) / s, (pos.y() - o.y()) / s)

    def to_widget(self, x, y) -> QPointF:
        o, s = self._origin(), self._scale()
        return QPointF(o.x() + x * s, o.y() + y * s)

    def page_rect(self) -> QRectF:
        o, s = self._origin(), self._scale()
        return QRectF(o.x(), o.y(), self.doc.width * s, self.doc.height * s)

    def set_zoom(self, z, anchor: QPointF | None = None):
        z = max(self.MIN_ZOOM, min(self.MAX_ZOOM, z))
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        d = self.to_doc(anchor)
        self.zoom = z
        # keep the anchored document point under the anchor
        w = self.to_widget(d.x(), d.y())
        self.pan += anchor - w
        self.zoomChanged.emit(self.zoom)
        self.update()

    def zoom_in(self, anchor=None):
        self.set_zoom(self.zoom * 1.25, anchor)

    def zoom_out(self, anchor=None):
        self.set_zoom(self.zoom / 1.25, anchor)

    def reset_view(self):
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.zoomChanged.emit(1.0)
        self.update()

    # ----------------------------------------------------------------- images
    def qimage_for(self, path) -> QImage | None:
        img = self._images.get(path)
        if img is None:
            img = QImage(path)
            if img.isNull():
                return None
            self._images[path] = img
        return img

    def add_image_file(self, path, x=None, y=None) -> bool:
        img = self.qimage_for(path)
        if img is None:
            return False
        dw, dh = self.doc.width, self.doc.height
        s = min(dw * 0.6 / img.width(), dh * 0.6 / img.height(), 1.0 if img.width() > 400 else 2.0)
        w, h = img.width() * s, img.height() * s
        if x is None:
            x, y = dw / 2, dh / 2
        item = ImageItem(path, x - w / 2, y - h / 2, w, h)
        self.doc.add_image(item)
        self.historyChanged.emit()
        self.update()
        return True

    def add_background_image(self, path) -> bool:
        """Place an image fitted to the whole board (slide annotation)."""
        img = self.qimage_for(path)
        if img is None:
            return False
        dw, dh = self.doc.width, self.doc.height
        s = min(dw / img.width(), dh / img.height())
        w, h = img.width() * s, img.height() * s
        self.doc.add_image(ImageItem(path, (dw - w) / 2, (dh - h) / 2, w, h))
        self.historyChanged.emit()
        self.update()
        return True

    def delete_selected(self):
        if self.selected is not None:
            self.doc.remove_image(self.selected)
            self.selected = None
            self.selectionChanged.emit(None)
            self.historyChanged.emit()
            self.update()

    # -------------------------------------------------------------- commands
    def undo(self):
        if self.doc.drawing:
            self.doc.end_stroke()
        self.hand_drawing = False
        self.doc.undo()
        self.selected = None
        self.historyChanged.emit()
        self.update()

    def redo(self):
        self.doc.redo()
        self.historyChanged.emit()
        self.update()

    def clear(self):
        self.hand_drawing = False
        if self.doc.drawing:
            self.doc.end_stroke()
        self.doc.clear(include_images=True)
        self.selected = None
        self.historyChanged.emit()
        self.update()

    def export_image(self) -> QImage:
        img = QImage(self.doc.width, self.doc.height, QImage.Format_ARGB32)
        img.fill(QColor(theme.CANVAS))
        p = QPainter(img)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for it in self.doc.images:
            q = self.qimage_for(it.path)
            if q:
                p.drawImage(QRectF(it.x, it.y, it.w, it.h), q)
        p.drawImage(0, 0, self._ink_img)
        p.end()
        return img

    # --------------------------------------------------------- stroke helpers
    def _stroke_params(self):
        if self.tool == "eraser":
            return (0, 0, 0), self.eraser_size, True
        return self.color, self.pen_size, False

    def _begin(self, d: QPointF):
        c, w, er = self._stroke_params()
        self.doc.begin_stroke(d.x(), d.y(), c, w, er)
        self._update_doc_rect(d.x() - w, d.y() - w, d.x() + w, d.y() + w)

    def _extend(self, d: QPointF):
        r = self.doc.extend_stroke(d.x(), d.y())
        if r:
            self._update_doc_rect(*r)

    def _end(self):
        if self.doc.drawing:
            self.doc.end_stroke()
            self.historyChanged.emit()

    def _update_doc_rect(self, x0, y0, x1, y1):
        a, b = self.to_widget(x0, y0), self.to_widget(x1, y1)
        self.update(QRectF(a, b).normalized().adjusted(-4, -4, 4, 4).toAlignedRect())

    # ------------------------------------------------- remote / hand interface
    def remote_click(self, button: str, pos: QPointF) -> str:
        """Remote button at the hand position. Returns a short feedback text."""
        d = self.to_doc(pos)
        if button == "left":
            if self.tool in ("pen", "eraser"):          # Next on the board = Pen down / Pen up
                if self.pen_down or self.hand_drawing:
                    self.set_pen_down(False)
                    if self.hand_drawing:                # a line started by the finger
                        self.hand_drawing, self._finger_drawing = False, False
                        self._end()
                        self.modeChanged.emit(self.mode_text())
                    return "Pen up"
                self.set_pen_down(True)
                self.hand_drawing, self._finger_drawing = True, False
                self._hand_last_seen = time.time()
                self._begin(d)
                self.modeChanged.emit(self.mode_text())
                return "Pen down — the hand writes · Next again to lift the pen"
            if self.tool == "zoom":
                self.zoom_in(pos)
                return f"Zoom {self.zoom * 100:.0f}%"
            if self.tool == "image":
                self.requestImage.emit(d.x(), d.y())
                return ""
            if self.tool == "select":
                if self.selected is not None and self._drag and self._drag[0] == "hand-move":
                    self._finish_hand_move()
                    return "Image dropped"
                it = self.doc.image_at(d.x(), d.y())
                self.selected = it
                self.selectionChanged.emit(it)
                if it:
                    self._drag = ("hand-move", it, (it.x, it.y), d)
                    self.update()
                    return "Image grabbed — move your hand, Next to drop"
                self.update()
                return ""
            self._trail.append((d, time.time()))
            self._trail_timer.start()
            self.update()
            return ""
        # right button
        if self.pen_down or self.hand_drawing:
            self.set_pen_down(False)
            if self.hand_drawing:
                self.hand_drawing, self._finger_drawing = False, False
                self._end()
                self.modeChanged.emit(self.mode_text())
            return "Pen up"
        if self.tool == "zoom":
            self.zoom_out(pos)
            return f"Zoom {self.zoom * 100:.0f}%"
        if self.tool == "select" and self._drag and self._drag[0] == "hand-move":
            it, old = self._drag[1], self._drag[2]
            it.x, it.y = old
            self._drag = None
            self.update()
            return "Move cancelled"
        if self.tool in ("pen", "eraser") and self.doc.can_undo():
            self.undo()
            return "Undo"
        return ""

    def set_pen_down(self, on: bool):
        """"Pen down" button (friend's version): while it is down, the hand writes whenever it
        is over the board, and the line stops when the hand leaves it (e.g. to press the button
        again)."""
        self.pen_down = bool(on) and self.tool in ("pen", "eraser")
        if not self.pen_down and self.hand_drawing and not self._finger_drawing:
            self.hand_drawing = False
            self._end()
        self.modeChanged.emit(self.mode_text())
        self.update()

    def hand_off_canvas(self):
        """The hand left the board (toolbar, buttons...): end the hand line."""
        if self.hand_drawing and (self._finger_drawing or self.pen_down):
            self.hand_drawing, self._finger_drawing = False, False
            self._end()
            self.modeChanged.emit(self.mode_text())

    def finger_pen(self, down: bool, pos: QPointF | None):
        """Writing with the finger: index alone up = pen down, any other hand shape = pen up
        (core/gestures.py). ``pos``: hand position on the canvas (widget coordinates) or None.
        Only for the pen and the eraser; a line started with the remote is left to the remote."""
        if self.tool not in ("pen", "eraser"):
            return
        if down and pos is not None and not self.hand_drawing:
            self.hand_drawing, self._finger_drawing = True, True
            self._hand_last_seen = time.time()
            self._begin(self.to_doc(pos))
            self.modeChanged.emit(self.mode_text())
        elif not down and self.hand_drawing and self._finger_drawing:
            self.hand_drawing, self._finger_drawing = False, False
            self._end()
            self.modeChanged.emit(self.mode_text())

    def _finish_hand_move(self):
        _, it, old, _ = self._drag
        self.doc.move_image(it, old, (it.x, it.y))
        self._drag = None
        self.historyChanged.emit()

    MAX_JUMP_PX = 300                  # hand jump (widget pixels) that starts a new line

    def hand_move(self, pos: QPointF | None):
        """Hand pointer update (widget coordinates, None when not on canvas)."""
        self._hand_move(pos)
        if pos is not None:
            self._hand_widget = QPointF(pos)             # last place the hand was seen on the board

    def _hand_move(self, pos: QPointF | None):
        if pos is None:
            if self.hand_drawing and time.time() - self._hand_last_seen > 0.8:
                self.hand_drawing = False
                self._end()
                self.modeChanged.emit(self.mode_text())
            self._hand_doc = None
            return
        self._hand_last_seen = time.time()
        d = self.to_doc(pos)
        self._hand_doc = d
        self.pointerMoved.emit((d.x(), d.y()))
        if self.pen_down and not self.hand_drawing and self.tool in ("pen", "eraser"):
            self.hand_drawing, self._finger_drawing = True, False      # back on the board: new line
            self._begin(d)
            self.modeChanged.emit(self.mode_text())
            return
        if self.hand_drawing and self.doc.drawing:
            last = self._hand_widget
            if last is not None and (pos - last).manhattanLength() > self.MAX_JUMP_PX:
                self._end()                              # the hand was lost and found far away:
                self._begin(d)                           # new line instead of a long straight one
            else:
                self._extend(d)
        elif self._drag and self._drag[0] == "hand-move":
            _, it, old, start = self._drag
            it.x, it.y = old[0] + d.x() - start.x(), old[1] + d.y() - start.y()
            self.update()
        elif self.tool == "pointer":
            self._trail.append((d, time.time()))
            self._trail_timer.start()
            self.update()

    def hand_hint(self):
        """How the global hand cursor should look over the canvas."""
        if self.tool in ("pen", "eraser"):
            size = (self.pen_size if self.tool == "pen" else self.eraser_size) * self._scale()
            col = QColor(*self.color) if self.tool == "pen" else QColor("#94A3B8")
            return {"color": col, "radius": max(4.0, size / 2), "active": self.hand_drawing,
                    "label": ("Drawing" if self.hand_drawing else
                              "Pen down — move onto the board" if self.pen_down else
                              TOOL_NAMES[self.tool] + " · index alone = write")}
        return {"color": QColor(theme.ACCENT), "radius": 7, "active": False, "label": TOOL_NAMES[self.tool]}

    def _decay_trail(self):
        now = time.time()
        self._trail = [(p, t) for p, t in self._trail if now - t < 0.6]
        if not self._trail:
            self._trail_timer.stop()
        self.update()

    # ------------------------------------------------------------ mouse input
    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        d = self.to_doc(pos)
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self._space):
            self._drag = ("pan", pos, QPointF(self.pan))
            self.setCursor(Qt.ClosedHandCursor)
            return
        if e.button() == Qt.RightButton:
            if self.tool == "zoom":
                self.zoom_out(pos)
            return
        if e.button() != Qt.LeftButton:
            return
        if self.tool in ("pen", "eraser"):
            self._begin(d)
        elif self.tool == "zoom":
            self._drag = ("zoom-pan", pos, QPointF(self.pan), False)
        elif self.tool == "image":
            self.requestImage.emit(d.x(), d.y())
        elif self.tool == "select":
            it = self.selected
            if it and self._handle_rect(it).contains(pos):
                self._drag = ("resize", it, (it.x, it.y, it.w, it.h), d)
                return
            it = self.doc.image_at(d.x(), d.y())
            self.selected = it
            self.selectionChanged.emit(it)
            if it:
                self._drag = ("move", it, (it.x, it.y), d)
            self.update()
        elif self.tool == "pointer":
            self._trail.append((d, time.time()))
            self._trail_timer.start()

    def mouseMoveEvent(self, e):
        pos = e.position()
        d = self.to_doc(pos)
        self._mouse_doc = d
        self.pointerMoved.emit((d.x(), d.y()))
        drag = self._drag
        if drag and drag[0] == "pan":
            self.pan = drag[2] + (pos - drag[1])
            self.update()
            return
        if drag and drag[0] == "zoom-pan":
            delta = pos - drag[1]
            if abs(delta.x()) + abs(delta.y()) > 4:
                self._drag = ("zoom-pan", drag[1], drag[2], True)
                self.pan = drag[2] + delta
            self.update()
            return
        if self.doc.drawing and not self.hand_drawing and e.buttons() & Qt.LeftButton:
            self._extend(d)
        elif drag and drag[0] == "move":
            _, it, old, start = drag
            it.x, it.y = old[0] + d.x() - start.x(), old[1] + d.y() - start.y()
            self.update()
        elif drag and drag[0] == "resize":
            _, it, (x, y, w, h), start = drag
            k = max(0.1, (w + d.x() - start.x()) / w)
            it.w, it.h = w * k, h * k
            self.update()
        elif self.tool == "pointer" and e.buttons() & Qt.LeftButton:
            self._trail.append((d, time.time()))
            self._trail_timer.start()
        if self.tool in ("pen", "eraser"):
            self.update()                 # brush preview follows the mouse

    def mouseReleaseEvent(self, e):
        drag, self._drag = self._drag, None
        if drag and drag[0] == "pan":
            self.set_tool(self.tool)
            return
        if drag and drag[0] == "zoom-pan":
            if not drag[3]:
                self.zoom_in(e.position())
            return
        if drag and drag[0] == "move":
            it, old = drag[1], drag[2]
            self.doc.move_image(it, old, (it.x, it.y))
            self.historyChanged.emit()
        elif drag and drag[0] == "resize":
            it = drag[1]
            self.doc.modified = True
            self.historyChanged.emit()
        if e.button() == Qt.LeftButton and self.doc.drawing and not self.hand_drawing:
            self._end()
        self.update()

    def leaveEvent(self, e):
        self._mouse_doc = None
        self.pointerMoved.emit(None)
        self.update()

    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.set_zoom(self.zoom * (1.12 ** steps), e.position())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.setCursor(Qt.OpenHandCursor)
        elif e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.selected:
            self.delete_selected()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.set_tool(self.tool)
        else:
            super().keyReleaseEvent(e)

    def _handle_rect(self, it) -> QRectF:
        p = self.to_widget(it.x + it.w, it.y + it.h)
        return QRectF(p.x() - 8, p.y() - 8, 16, 16)

    # ---------------------------------------------------------------- painting
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(theme.CANVAS_SURROUND))
        page = self.page_rect()
        # soft shadow
        for i, a in ((10, 18), (6, 28), (3, 40)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(page.adjusted(-i, -i + 4, i, i + 4), 8 + i, 8 + i)
        path = QPainterPath()
        path.addRoundedRect(page, 6, 6)
        p.save()
        p.setClipPath(path)
        p.fillRect(page, QColor(theme.CANVAS))
        s = self._scale()
        if self.show_grid:
            p.setPen(QPen(QColor(226, 230, 240), 1))
            step = 60 * s
            x = page.left()
            while x < page.right():
                p.drawLine(QPointF(x, page.top()), QPointF(x, page.bottom()))
                x += step
            y = page.top()
            while y < page.bottom():
                p.drawLine(QPointF(page.left(), y), QPointF(page.right(), y))
                y += step
        for it in self.doc.images:
            q = self.qimage_for(it.path)
            if q is not None:
                p.drawImage(QRectF(self.to_widget(it.x, it.y), self.to_widget(it.x + it.w, it.y + it.h)), q)
        p.drawImage(page, self._ink_img)
        p.restore()

        # selection frame
        it = self.selected
        if it is not None and it in self.doc.images:
            r = QRectF(self.to_widget(it.x, it.y), self.to_widget(it.x + it.w, it.y + it.h))
            p.setPen(QPen(QColor(theme.ACCENT), 2, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r)
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(self._handle_rect(it).center(), 6, 6)

        # pointer trail
        if self._trail:
            now = time.time()
            for i, (d, t) in enumerate(self._trail):
                a = max(0.0, 1 - (now - t) / 0.6)
                w = self.to_widget(d.x(), d.y())
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(49, 92, 67, int(200 * a)))       # pointer trail: green
                rr = 3 + 5 * a
                p.drawEllipse(w, rr, rr)

        # brush preview under the mouse
        if self._mouse_doc is not None and self.tool in ("pen", "eraser"):
            size = (self.pen_size if self.tool == "pen" else self.eraser_size) * s
            w = self.to_widget(self._mouse_doc.x(), self._mouse_doc.y())
            if self.tool == "pen":
                p.setPen(QPen(QColor(*self.color, 160), 1))
                p.setBrush(QColor(*self.color, 60))
            else:
                p.setPen(QPen(QColor(100, 116, 139), 1.2, Qt.DashLine))
                p.setBrush(QColor(255, 255, 255, 90))
            p.drawEllipse(w, max(2.0, size / 2), max(2.0, size / 2))
