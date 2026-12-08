"""Image viewer and presentation mode (lesson slides and imported images)."""
from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from . import icons, lesson, theme
from .widgets import ConfirmDialog, IconButton, button, hsep, label, vsep

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff)"


class ImageView(QWidget):
    """Zoomable / pannable image display. Remote: Next = next, Previous = previous."""

    zoomChanged = Signal(float)
    navigate = Signal(int)
    activity = Signal()

    def __init__(self):
        super().__init__()
        self.setProperty("acceptsRemote", True)
        self.setMouseTracking(True)
        self.img: QImage | None = None
        self.zoom = 1.0
        self.pan = QPointF()
        self.bg = QColor(theme.CANVAS_SURROUND)
        self._drag = None
        self.setFocusPolicy(Qt.StrongFocus)

    def set_image(self, img: QImage | None):
        self.img = img
        self.reset()

    def fit_scale(self):
        if not self.img:
            return 1.0
        m = 24 if self.bg != QColor("black") else 0
        return min((self.width() - 2 * m) / self.img.width(), (self.height() - 2 * m) / self.img.height())

    def reset(self):
        self.zoom, self.pan = 1.0, QPointF()
        self.zoomChanged.emit(self.zoom)
        self.update()

    def set_zoom(self, z, anchor=None):
        z = max(0.1, min(10.0, z))
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        c = QPointF(self.width() / 2, self.height() / 2) + self.pan
        self.pan += (anchor - c) * (1 - z / self.zoom)
        self.zoom = z
        self.zoomChanged.emit(z)
        self.update()

    def zoom_in(self, anchor=None):
        self.set_zoom(self.zoom * 1.25, anchor)

    def zoom_out(self, anchor=None):
        self.set_zoom(self.zoom / 1.25, anchor)

    def image_rect(self) -> QRectF:
        s = self.fit_scale() * self.zoom
        w, h = self.img.width() * s, self.img.height() * s
        c = QPointF(self.width() / 2, self.height() / 2) + self.pan
        return QRectF(c.x() - w / 2, c.y() - h / 2, w, h)

    def remote_click(self, button, pos):
        self.navigate.emit(1 if button == "left" else -1)
        return ""

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), self.bg)
        if self.img is None:
            pm = icons.pixmap("images", 44, theme.TEXT3)
            p.drawPixmap(int(self.width() / 2 - 22), int(self.height() / 2 - 50), pm)
            p.setPen(QColor(theme.TEXT2))
            p.drawText(QRectF(0, self.height() / 2 + 8, self.width(), 24), Qt.AlignCenter,
                       "No image — use Upload to add images")
            return
        r = self.image_rect()
        if self.bg != QColor("black"):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 70))
            p.drawRoundedRect(r.adjusted(-2, 4, 2, 8), 6, 6)
        p.drawImage(r, self.img)

    def wheelEvent(self, e):
        s = e.angleDelta().y() / 120
        if s:
            self.set_zoom(self.zoom * (1.12 ** s), e.position())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = (e.position(), QPointF(self.pan), False)
        elif e.button() == Qt.RightButton:
            self.navigate.emit(-1)

    def mouseMoveEvent(self, e):
        self.activity.emit()
        if self._drag:
            start, pan, moved = self._drag
            d = e.position() - start
            if moved or abs(d.x()) + abs(d.y()) > 5:
                self._drag = (start, pan, True)
                self.pan = pan + d
                self.setCursor(Qt.ClosedHandCursor)
                self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and e.button() == Qt.LeftButton:
            moved = self._drag[2]
            self._drag = None
            self.setCursor(Qt.ArrowCursor)
            if not moved and self.zoom <= 1.0:
                self.navigate.emit(1)        # click = next slide when not zoomed

    def mouseDoubleClickEvent(self, e):
        self.reset()


class ViewerPage(QWidget):
    goHome = Signal()
    toast = Signal(str, str)
    annotate = Signal(str)                  # image path -> whiteboard
    presentationChanged = Signal(bool)

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.collection = "lesson"
        self.items: list[str] = []
        self.index = -1
        self.presenting = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.topbar = self._build_topbar()
        root.addWidget(self.topbar)
        body = QHBoxLayout()
        body.setSpacing(0)
        root.addLayout(body, 1)
        self.library = self._build_library()
        body.addWidget(self.library)
        self.stage = QWidget()
        self.view = ImageView()
        self.view.setParent(self.stage)
        self.view.navigate.connect(self.step)
        self.view.activity.connect(self.poke_controls)
        self.view.zoomChanged.connect(lambda z: self.zoom_lbl.setText(f"{z * 100:.0f}%"))
        self.pres_bar = self._build_presentation_bar(self.stage)
        self.stage.resizeEvent = self._layout_stage
        body.addWidget(self.stage, 1)
        self.info = self._build_info()
        body.addWidget(self.info)
        self._hide_timer = QTimer(self, singleShot=True, interval=2500, timeout=self._fade_bar)
        for seq, fn in (("Right", lambda: self.step(1)), ("Left", lambda: self.step(-1)),
                        ("PgDown", lambda: self.step(1)), ("PgUp", lambda: self.step(-1)),
                        ("+", self.view.zoom_in), ("-", self.view.zoom_out), ("0", self.view.reset),
                        ("F5", lambda: self.set_presentation(True))):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self.setMouseTracking(True)
        self.stage.setMouseTracking(True)

    # ----------------------------------------------------------------- build
    def _build_topbar(self):
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(72)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(6)
        back = button("Home", "home", tip="Back to the main menu")
        back.setFocusPolicy(Qt.NoFocus)
        back.clicked.connect(self.goHome.emit)
        lay.addWidget(back)
        self.title = label("Presentations", "h2")
        lay.addWidget(self.title)
        lay.addSpacing(10)
        lay.addStretch()
        up = button("Upload", "upload", tip="Add images from your computer")
        up.clicked.connect(self.upload)
        lay.addWidget(up)
        lay.addSpacing(6)
        lay.addWidget(vsep())
        zo = button("Zoom out", "zoom-out", tip="Zoom out (−)")
        zo.clicked.connect(lambda: self.view.zoom_out())
        self.zoom_lbl = label("100%")
        self.zoom_lbl.setFixedWidth(52)
        self.zoom_lbl.setAlignment(Qt.AlignCenter)
        self.zoom_lbl.setStyleSheet("font-weight:700;")
        zi = button("Zoom in", "zoom-in", tip="Zoom in (+)")
        zi.clicked.connect(lambda: self.view.zoom_in())
        zr = button("Reset", "reset", tip="Back to the original view (0)")
        zr.clicked.connect(lambda: self.view.reset())
        for w in (zo, self.zoom_lbl, zi, zr):
            lay.addWidget(w)
        lay.addWidget(vsep())
        self.btn_prev = button("Previous", "chevron-left", tip="Previous (← / remote Previous)")
        self.btn_prev.clicked.connect(lambda: self.step(-1))
        self.counter = label("0 / 0")
        self.counter.setFixedWidth(64)
        self.counter.setAlignment(Qt.AlignCenter)
        self.counter.setStyleSheet("font-weight:700;")
        self.btn_next = button("Next", "chevron-right", tip="Next (→ / remote Next)")
        self.btn_next.clicked.connect(lambda: self.step(1))
        for w in (self.btn_prev, self.counter, self.btn_next):
            lay.addWidget(w)
        for b in bar.findChildren(QPushButton):
            b.setFocusPolicy(Qt.NoFocus)      # remote keys go to the slides, not to a focused button
        lay.addWidget(vsep())
        ann = button("Annotate", "edit", tip="Open this image on the whiteboard to draw on it")
        ann.clicked.connect(self._annotate)
        lay.addWidget(ann)
        pres = button("Present", "play", kind="primary", tip="Presentation mode (F5) — Esc to exit")
        pres.clicked.connect(lambda: self.set_presentation(True))
        lay.addWidget(pres)
        return bar

    def _build_library(self):
        f = QFrame()
        f.setObjectName("LeftPanel")
        f.setFixedWidth(250)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(14, 16, 14, 14)
        lay.setSpacing(8)
        lay.addWidget(label("LIBRARY", "faint"))
        self.coll_buttons = {}
        for key, ic, text, tip in (("lesson", "book", lesson.LESSON_TITLE, "Built-in demonstration lesson"),
                                   ("images", "images", "My images", "Images you uploaded")):
            b = QPushButton("  " + text)
            b.setProperty("nav", True)
            b.setCheckable(True)
            b.setIcon(icons.icon(ic, theme.TEXT2, theme.ACCENT))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.open_collection(k))
            self.coll_buttons[key] = b
            lay.addWidget(b)
        lay.addSpacing(6)
        lay.addWidget(hsep())
        lay.addSpacing(2)
        self.list_title = label("SLIDES", "faint")
        lay.addWidget(self.list_title)
        self.thumbs = QListWidget()
        self.thumbs.setIconSize(QSize(188, 106))
        self.thumbs.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.thumbs.setSpacing(2)
        self.thumbs.currentRowChanged.connect(self._row_changed)
        lay.addWidget(self.thumbs, 1)
        self.btn_remove = button("Remove from library", "trash", kind="ghost", icon_color=theme.TEXT2)
        self.btn_remove.clicked.connect(self._remove_current)
        lay.addWidget(self.btn_remove)
        return f

    def _build_info(self):
        f = QFrame()
        f.setObjectName("Panel")
        f.setFixedWidth(260)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(10)
        lay.addWidget(label("IMAGE INFORMATION", "faint"))
        self.info_name = label("—", "h3", wrap=True)
        lay.addWidget(self.info_name)
        self.info_vals = {}
        for k in ("Dimensions", "Format", "File size", "Position", "Zoom"):
            row = QHBoxLayout()
            kl = label(k)
            kl.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
            v = label("—", "mono")
            row.addWidget(kl)
            row.addStretch()
            row.addWidget(v)
            lay.addLayout(row)
            self.info_vals[k] = v
        self.view.zoomChanged.connect(lambda z: self.info_vals["Zoom"].setText(f"{z * 100:.0f}%"))
        lay.addSpacing(6)
        lay.addWidget(hsep())
        lay.addWidget(label("NOTES", "faint"))
        self.notes = label("", wrap=True)
        self.notes.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
        lay.addWidget(self.notes)
        lay.addStretch()
        tip = label("Remote / mouse simulation:\nNext (left click) → next image\nPrevious (right click) → previous image",
                    wrap=True)
        tip.setStyleSheet(f"color:{theme.TEXT3}; font-size:11px;")
        lay.addWidget(tip)
        return f

    def _build_presentation_bar(self, parent):
        f = QFrame(parent)
        f.setProperty("floating", True)
        lay = QHBoxLayout(f)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        p = IconButton("chevron-left", "Previous")
        p.clicked.connect(lambda: self.step(-1))
        self.pres_counter = label("")
        self.pres_counter.setStyleSheet("font-weight:700; padding: 0 8px;")
        n = IconButton("chevron-right", "Next")
        n.clicked.connect(lambda: self.step(1))
        zi = IconButton("zoom-in", "Zoom in")
        zi.clicked.connect(lambda: self.view.zoom_in())
        zo = IconButton("zoom-out", "Zoom out")
        zo.clicked.connect(lambda: self.view.zoom_out())
        ex = IconButton("x", "Exit presentation (Esc)")
        ex.clicked.connect(lambda: self.set_presentation(False))
        for w in (p, self.pres_counter, n, vsep(), zo, zi, vsep(), ex):
            lay.addWidget(w)
        f.hide()
        return f

    def _layout_stage(self, e=None):
        self.view.setGeometry(0, 0, self.stage.width(), self.stage.height())
        b = self.pres_bar
        b.adjustSize()
        b.move((self.stage.width() - b.width()) // 2, self.stage.height() - b.height() - 24)
        b.raise_()

    # ------------------------------------------------------------ collections
    def open_collection(self, key):
        self.collection = key
        for k, b in self.coll_buttons.items():
            b.setChecked(k == key)
        if key == "lesson":
            self.items = lesson.ensure_lesson()
            self.title.setText("Presentations")
            self.list_title.setText("SLIDES")
        else:
            self.items = [p for p in self.ctrl.settings.get("images", []) if os.path.exists(p)]
            self.title.setText("Image Viewer")
            self.list_title.setText("IMAGES")
        self.btn_remove.setVisible(key == "images")
        self.thumbs.blockSignals(True)
        self.thumbs.clear()
        for i, path in enumerate(self.items):
            it = QListWidgetItem(self._thumb(path), f"{i + 1}. {os.path.basename(path)}")
            it.setToolTip(path)
            self.thumbs.addItem(it)
        self.thumbs.blockSignals(False)
        self.show_index(0 if self.items else -1)

    def _thumb(self, path):
        r = QImageReader(path)
        r.setAutoTransform(True)
        size = r.size()
        if size.isValid():
            r.setScaledSize(size.scaled(QSize(200, 112), Qt.KeepAspectRatio))
        img = r.read()
        pm = QPixmap(200, 112)
        pm.fill(QColor(theme.BG0))
        if not img.isNull():
            p = QPainter(pm)
            p.drawImage(QPointF((200 - img.width()) / 2, (112 - img.height()) / 2), img)
            p.end()
        return QIcon(pm)

    def show_index(self, i):
        self.index = i
        if i < 0 or i >= len(self.items):
            self.view.set_image(None)
            self.counter.setText("0 / 0")
            self.info_name.setText("No image")
            for v in self.info_vals.values():
                v.setText("—")
            self.notes.setText("Upload images to build your own presentation." if self.collection == "images" else "")
            self._sync_buttons()
            return
        path = self.items[i]
        r = QImageReader(path)
        r.setAutoTransform(True)
        img = r.read()
        self.view.set_image(img if not img.isNull() else None)
        n = len(self.items)
        self.counter.setText(f"{i + 1} / {n}")
        self.pres_counter.setText(f"{i + 1} / {n}")
        self.thumbs.blockSignals(True)
        self.thumbs.setCurrentRow(i)
        self.thumbs.blockSignals(False)
        self.info_name.setText(os.path.basename(path))
        self.info_vals["Dimensions"].setText(f"{img.width()} × {img.height()}" if not img.isNull() else "unreadable")
        self.info_vals["Format"].setText((bytes(r.format()).decode() or os.path.splitext(path)[1][1:]).upper())
        try:
            size = os.path.getsize(path)
            self.info_vals["File size"].setText(f"{size / 1024:.0f} KB" if size < 1 << 20 else f"{size / (1 << 20):.1f} MB")
        except OSError:
            self.info_vals["File size"].setText("—")
        self.info_vals["Position"].setText(f"{i + 1} of {n}")
        self.notes.setText(lesson.NOTES.get(i + 1, "") if self.collection == "lesson" else path)
        self._sync_buttons()

    def _sync_buttons(self):
        n = len(self.items)
        self.btn_prev.setEnabled(self.index > 0)
        self.btn_next.setEnabled(0 <= self.index < n - 1)
        self.btn_remove.setEnabled(self.collection == "images" and self.index >= 0)

    def _row_changed(self, row):
        if row >= 0:
            self.show_index(row)

    def step(self, d):
        if not self.items:
            return
        j = self.index + d
        if 0 <= j < len(self.items):
            self.show_index(j)
        else:
            self.toast.emit("Last image" if d > 0 else "First image", "info")

    def upload(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Upload images", "", IMAGE_FILTER)
        if not paths:
            return
        lib = self.ctrl.settings.setdefault("images", [])
        added = 0
        for p in paths:
            if not QImageReader(p).canRead():
                continue
            if p not in lib:
                lib.append(p)
                added += 1
        self.ctrl.save_settings()
        self.open_collection("images")
        if added:
            self.show_index(len(self.items) - 1)
        self.toast.emit(f"{added} image(s) added" if added else "No new readable image", "success" if added else "warning")

    def _remove_current(self):
        if self.collection != "images" or self.index < 0:
            return
        path = self.items[self.index]
        if not ConfirmDialog.ask(self, "Remove image?", f"Remove “{os.path.basename(path)}” from the library? "
                                 "The file on disk is not deleted.", ok="Remove"):
            return
        self.ctrl.settings["images"].remove(path)
        self.ctrl.save_settings()
        i = self.index
        self.open_collection("images")
        self.show_index(min(i, len(self.items) - 1))

    def _annotate(self):
        if 0 <= self.index < len(self.items):
            self.annotate.emit(self.items[self.index])

    # ---------------------------------------------------------- presentation
    def set_presentation(self, on):
        if on and self.index < 0:
            self.toast.emit("Nothing to present", "warning")
            return
        self.presenting = on
        self.topbar.setVisible(not on)
        self.library.setVisible(not on)
        self.info.setVisible(not on)
        self.view.bg = QColor("black") if on else QColor(theme.CANVAS_SURROUND)
        self.pres_bar.setVisible(on)
        self.view.reset()
        self._layout_stage()
        if on:
            self._hide_timer.start()
            self.view.setFocus()
        self.presentationChanged.emit(on)
        self.ctrl.mode_text = "Presentation" if on else ("Presentations" if self.collection == "lesson" else "Image viewer")
        self.ctrl.statusChanged.emit()

    def poke_controls(self):
        """Mouse / hand activity: show the minimal controls again."""
        if self.presenting:
            self.pres_bar.show()
            self._hide_timer.start()

    def _fade_bar(self):
        if self.presenting:
            self.pres_bar.hide()

    def mouseMoveEvent(self, e):
        self.poke_controls()
        super().mouseMoveEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.presenting:
            self.set_presentation(False)
        else:
            super().keyPressEvent(e)

    def hand_hint(self, local_pos):
        # presenting: a bigger cursor so the audience sees what the presenter points at
        return {"color": QColor(theme.ACCENT), "radius": 14 if self.presenting else 8, "active": False,
                "label": "" if self.presenting else "Next ▸ / ◂ Previous"}

    def on_show(self):
        self.ctrl.mode_text = "Presentations" if self.collection == "lesson" else "Image viewer"
        self.ctrl.statusChanged.emit()
