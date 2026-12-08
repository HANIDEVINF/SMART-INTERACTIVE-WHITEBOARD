"""Interactive whiteboard workspace (main teaching screen)."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

from core import settings as cfg
from core.drawing import Document
from . import icons, theme
from .canvas import TOOL_NAMES, CanvasWidget
from .widgets import (ConfirmDialog, IconButton, StatusChips, VideoView, button, hsep, label, vsep)

TOOL_INFO = {
    "pointer": ("pointer", "Point at the board. Leaves a short trail.",
                "Next: flash · Previous: back"),
    "pen": ("pen", "Free drawing. Click Pen up / Pen down (or press Next on the board) and the hand writes; or raise the index finger "
                   "alone to write; open the hand (or stick the thumb out) to move without writing.",
            "Index alone: write · Next: start / stop drawing · Previous: undo"),
    "eraser": ("eraser", "Erases ink only — images stay intact. Index finger alone = erase.",
               "Index alone: erase · Next: start / stop erasing · Previous: undo"),
    "image": ("image", "Insert an image from a file at the clicked position.",
              "Next: insert image here"),
    "select": ("select", "Select, move (drag) and resize (corner handle) images. Del removes.",
               "Next: grab / drop image · Previous: cancel move"),
    "zoom": ("zoom", "Click to zoom in, right-click to zoom out, drag to pan.",
             "Next: zoom in · Previous: zoom out"),
}


class Swatch(QToolButton):
    def __init__(self, name, rgb, size=34):
        super().__init__()
        self.rgb = rgb
        self.setCheckable(True)
        self.setFixedSize(size + 8, size + 8)
        self.setToolTip(name)
        self.setCursor(Qt.PointingHandCursor)
        self._s = size

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.rect().center()
        r = self._s / 2
        if self.isChecked():                            # selected: green ring
            p.setPen(QPen(QColor(theme.ACCENT), 3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(c) + QPointF(0.5, 0.5), r + 2.5, r + 2.5)
        elif self.underMouse():
            p.setPen(QPen(QColor(theme.BORDER_HI), 2))
            p.drawEllipse(QPointF(c) + QPointF(0.5, 0.5), r + 2.5, r + 2.5)
        p.setPen(QPen(QColor(theme.BORDER_HI), 1))
        p.setBrush(QColor(*self.rgb))
        p.drawEllipse(QPointF(c) + QPointF(0.5, 0.5), r - 1, r - 1)


class SizeButton(QToolButton):
    """Shows a dot whose diameter represents the pen / eraser size."""

    def __init__(self, name, size, dot, ring=False):
        super().__init__()
        self.value = size
        self._dot = dot
        self._ring = ring
        self.setCheckable(True)
        self.setFixedSize(44, 44)
        self.setToolTip(f"{name} ({size}px)")
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.rect().center()) + QPointF(0.5, 0.5)
        col = QColor(theme.ACCENT if self.isChecked() else theme.TEXT2)
        if self._ring:
            p.setPen(QPen(col, 1.5))
            p.setBrush(Qt.NoBrush)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(col)
        p.drawEllipse(c, self._dot / 2, self._dot / 2)


class Section(QFrame):
    def __init__(self, title, icon_name):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, 15, theme.TEXT3))
        head.addWidget(ic)
        head.addWidget(label(title, "faint"))
        head.addStretch()
        lay.addLayout(head)
        self.body = lay


def kv_row(key):
    row = QHBoxLayout()
    k = label(key)
    k.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
    v = label("—", "mono")
    v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    row.addWidget(k)
    row.addStretch()
    row.addWidget(v)
    return row, v


class TrackingPreview(VideoView):
    """Mini camera view showing the detected hand position and bounding box."""

    def __init__(self):
        super().__init__(radius=10, placeholder="Camera off")
        self.result = None
        self.corners = None
        self.setFixedHeight(150)

    def paint_overlay(self, p, r):
        if self.corners is not None:
            p.setPen(QPen(QColor(theme.ACCENT2), 1.5))
            pts = [self.to_widget(*c) for c in self.corners]
            for i in range(4):
                p.drawLine(pts[i], pts[(i + 1) % 4])
        res = self.result
        if res is not None and res.point is not None:
            col = QColor(theme.SUCCESS if res.status == "tracking" else theme.WARNING)
            if res.bbox:
                a, b = self.to_widget(res.bbox[0], res.bbox[1]), self.to_widget(res.bbox[2], res.bbox[3])
                p.setPen(QPen(col, 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(QRectF(a, b), 4, 4)
            c = self.to_widget(*res.point)
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(col)
            p.drawEllipse(c, 5, 5)


class WorkspacePage(QWidget):
    goHome = Signal()
    toggleFullscreen = Signal()
    openSettings = Signal()

    @property
    def pen_busy(self) -> bool:
        """The pen is down (drawing with the pointer)."""
        return self.canvas.hand_drawing
    toast = Signal(str, str)
    togglePanel = Signal()

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.session_path: str | None = None
        self._last_frame_t = 0.0
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_topbar())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)

        # canvas area with floating toolbars
        self.area = QWidget()
        self.canvas = CanvasWidget(self.area)
        self.draw_bar = self._build_draw_bar(self.area)
        self.mode_badge = self._build_mode_badge(self.area)
        self.area.resizeEvent = self._layout_area
        body.addWidget(self.area, 1)

        self.panel = self._build_right_panel()
        body.addWidget(self.panel)

        c = self.canvas
        c.historyChanged.connect(self._sync_history)
        c.zoomChanged.connect(self._sync_zoom)
        c.pointerMoved.connect(self._on_canvas_pointer)
        c.modeChanged.connect(self._on_mode)
        c.requestImage.connect(self._insert_image_at)
        c.selectionChanged.connect(self._sync_selection)
        ctrl.frame.connect(self._on_frame)
        ctrl.pointerChanged.connect(self._on_pointer_state)
        ctrl.calibrationChanged.connect(self._on_calibration)
        ctrl.statusChanged.connect(self._sync_tracking_status)
        self._on_calibration()

        for seq, fn in (("Ctrl+Z", c.undo), ("Ctrl+Y", c.redo), ("Ctrl+Shift+Z", c.redo),
                        ("Ctrl+S", self.save_session), ("Ctrl+O", self.open_session),
                        ("P", lambda: self.select_tool("pen")), ("E", lambda: self.select_tool("eraser")),
                        ("V", lambda: self.select_tool("pointer")), ("S", lambda: self.select_tool("select")),
                        ("Z", lambda: self.select_tool("zoom")), ("I", lambda: self.select_tool("image")),
                        ("Ctrl+0", c.reset_view), ("Ctrl++", lambda: c.zoom_in()),
                        ("Ctrl+-", lambda: c.zoom_out())):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self.select_tool("pen")
        self._sync_history()

    # ------------------------------------------------------------------ build
    def _build_topbar(self):
        """One horizontal toolbar: Home | tools | undo, redo, clear | status, file, settings.
        Large labelled buttons: they must be easy to hit with the hand."""
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(72)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(6)

        def tbutton(text, icon_name, tip, checkable=False):
            b = button(text, icon_name, tip=tip)
            b.setCheckable(checkable)
            b.setIconSize(QSize(22, 22))
            b.setFocusPolicy(Qt.NoFocus)      # the remote keys must not press the focused button
            return b

        home = tbutton("Home", "home", "Back to the main menu")
        home.clicked.connect(self.goHome.emit)
        lay.addWidget(home)
        lay.addWidget(vsep(36))
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_buttons = {}
        for t, text in (("pen", "Draw"), ("eraser", "Erase"), ("pointer", "Point"), ("image", "Images"),
                        ("select", "Move"), ("zoom", "Zoom")):
            b = tbutton(text, TOOL_INFO[t][0], TOOL_INFO[t][1], checkable=True)
            b.clicked.connect(lambda _=False, t=t: self.select_tool(t))
            self.tool_group.addButton(b)
            self.tool_buttons[t] = b
            lay.addWidget(b)
        lay.addWidget(vsep(36))
        self.btn_undo = tbutton("Undo", "undo", "Undo (Ctrl+Z)")
        self.btn_redo = tbutton("Redo", "redo", "Redo (Ctrl+Y)")
        self.btn_undo.clicked.connect(lambda: self.canvas.undo())
        self.btn_redo.clicked.connect(lambda: self.canvas.redo())
        clear = tbutton("Clear", "trash", "Clear the board")
        clear.clicked.connect(self.confirm_clear)
        for b in (self.btn_undo, self.btn_redo, clear):
            lay.addWidget(b)
        self._labelled = [home, *self.tool_buttons.values(), self.btn_undo, self.btn_redo, clear]
        lay.addStretch()
        self.chips = StatusChips(self.ctrl)
        lay.addWidget(self.chips)
        self.btn_full = IconButton("maximize", "Fullscreen (F11)", size=44)
        self.btn_full.clicked.connect(self.toggleFullscreen.emit)
        b_panel = IconButton("sidebar", "Show / hide details (file, zoom, camera)", size=44)
        b_panel.clicked.connect(self._toggle_panel)
        b_set = tbutton("Settings", "settings", "Camera, detection and remote settings")
        b_set.clicked.connect(self.openSettings.emit)
        self._labelled.append(b_set)
        self._full_text = {b: b.text() for b in self._labelled}     # text shown on wide screens
        for b in (self.btn_full, b_panel, b_set):
            lay.addWidget(b)
        return bar

    def _build_draw_bar(self, parent):
        f = QFrame(parent)
        f.setProperty("floating", True)
        lay = QHBoxLayout(f)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(4)
        # friend's "Pen up / Pen down": click it (or Next on the board) -> the hand writes on the board
        self.btn_pen = button("Pen up", "pen", tip="Pen down: the hand writes whenever it is on the board. "
                                                   "Click it again to lift the pen.")
        self.btn_pen.setCheckable(True)
        self.btn_pen.setFocusPolicy(Qt.NoFocus)
        self.btn_pen.setMinimumHeight(46)
        self.btn_pen.clicked.connect(self._toggle_pen)
        lay.addWidget(self.btn_pen)
        lay.addSpacing(6)
        lay.addWidget(vsep(26))
        lay.addSpacing(6)
        self.color_group = QButtonGroup(self)
        self.swatches = []
        for name, rgb in theme.PEN_COLORS:
            s = Swatch(name, rgb)
            s.clicked.connect(lambda _=False, rgb=rgb: self.set_color(rgb))
            self.color_group.addButton(s)
            self.swatches.append(s)
            lay.addWidget(s)
        lay.addSpacing(6)
        lay.addWidget(vsep(26))
        lay.addSpacing(6)
        self.pen_group = QButtonGroup(self)
        self.pen_buttons = []
        for (name, size), dot in zip(theme.PEN_SIZES, (4, 8, 14)):
            b = SizeButton(f"Pen: {name}", size, dot)
            b.clicked.connect(lambda _=False, s=size: self.set_pen_size(s))
            self.pen_group.addButton(b)
            self.pen_buttons.append(b)
            lay.addWidget(b)
        lay.addSpacing(6)
        lay.addWidget(vsep(26))
        lay.addSpacing(6)
        er = QLabel()
        er.setPixmap(icons.pixmap("eraser", 16, theme.TEXT3))
        er.setToolTip("Eraser size")
        lay.addWidget(er)
        self.er_group = QButtonGroup(self)
        self.er_buttons = []
        for (name, size), dot in zip(theme.ERASER_SIZES, (8, 14, 20)):
            b = SizeButton(f"Eraser: {name}", size, dot, ring=True)
            b.clicked.connect(lambda _=False, s=size: self.set_eraser_size(s))
            self.er_group.addButton(b)
            self.er_buttons.append(b)
            lay.addWidget(b)
        lay.addSpacing(6)
        lay.addWidget(vsep(26))
        lay.addSpacing(4)
        u = IconButton("undo", "Undo (Ctrl+Z)", size=46, icon_size=22)
        r = IconButton("redo", "Redo (Ctrl+Y)", size=46, icon_size=22)
        u.clicked.connect(lambda: self.canvas.undo())
        r.clicked.connect(lambda: self.canvas.redo())
        self.bar_undo, self.bar_redo = u, r
        for b in (u, r):
            lay.addWidget(b)
        f.adjustSize()
        return f

    def _build_mode_badge(self, parent):
        f = QFrame(parent)
        f.setProperty("floating", True)
        f.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay = QHBoxLayout(f)
        lay.setContentsMargins(12, 7, 14, 7)
        lay.setSpacing(8)
        self.mode_icon = QLabel()
        self.mode_text = label("")
        self.mode_text.setStyleSheet("font-weight:600; font-size:12px;")
        self.mode_src = label("")
        self.mode_src.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
        lay.addWidget(self.mode_icon)
        lay.addWidget(self.mode_text)
        lay.addWidget(self.mode_src)
        return f

    def _build_right_panel(self):
        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setFixedWidth(300)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 4, 0, 12)
        lay.setSpacing(0)
        sc.setWidget(inner)
        outer.addWidget(sc)

        # file: lesson name, new / open / save / export
        s = Section("FILE", "save")
        self.session_edit = QLineEdit("Untitled lesson")
        self.session_edit.setToolTip("Session name")
        self.session_edit.editingFinished.connect(lambda: self.canvas.setFocus())
        s.body.addWidget(self.session_edit)
        self.dirty_dot = label("")
        self.dirty_dot.setStyleSheet(f"color:{theme.WARNING}; font-size:13px;")
        s.body.addWidget(self.dirty_dot)
        fr = QGridLayout()
        fr.setSpacing(6)
        for k, (text, ic, fn) in enumerate((("New", "file-plus", self.new_session),
                                            ("Open", "open", self.open_session),
                                            ("Save", "save", self.save_session),
                                            ("Export PNG", "export", self.export_png))):
            b = button(text, ic)
            b.clicked.connect(fn)
            fr.addWidget(b, k // 2, k % 2)
        s.body.addLayout(fr)
        lay.addWidget(s)
        lay.addWidget(hsep())

        # tool properties
        s = Section("TOOL PROPERTIES", "settings")
        head = QHBoxLayout()
        self.prop_icon = QLabel()
        self.prop_title = label("", "h3")
        head.addWidget(self.prop_icon)
        head.addWidget(self.prop_title, 1)
        s.body.addLayout(head)
        self.prop_desc = label("", "muted", wrap=True)
        self.prop_desc.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
        s.body.addWidget(self.prop_desc)
        self.prop_remote = label("", wrap=True)
        self.prop_remote.setStyleSheet(f"color:{theme.ACCENT_HI}; font-size:12px;")
        s.body.addWidget(self.prop_remote)

        self.color_row = QWidget()
        cr = QHBoxLayout(self.color_row)
        cr.setContentsMargins(0, 4, 0, 0)
        self.color_preview = QLabel()
        self.color_preview.setFixedSize(22, 22)
        cr.addWidget(label("Colour"))
        cr.addStretch()
        self.color_hex = label("", "mono")
        cr.addWidget(self.color_hex)
        cr.addWidget(self.color_preview)
        s.body.addWidget(self.color_row)

        self.thick_row = QWidget()
        tr = QVBoxLayout(self.thick_row)
        tr.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        h.addWidget(label("Thickness"))
        h.addStretch()
        self.thick_val = label("", "mono")
        h.addWidget(self.thick_val)
        tr.addLayout(h)
        self.thick_slider = QSlider(Qt.Horizontal)
        self.thick_slider.setRange(1, 40)
        self.thick_slider.setToolTip("Pen thickness (px)")
        self.thick_slider.valueChanged.connect(lambda v: self.set_pen_size(v, from_slider=True))
        tr.addWidget(self.thick_slider)
        s.body.addWidget(self.thick_row)

        self.er_row = QWidget()
        er = QVBoxLayout(self.er_row)
        er.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        h.addWidget(label("Eraser size"))
        h.addStretch()
        self.er_val = label("", "mono")
        h.addWidget(self.er_val)
        er.addLayout(h)
        self.er_slider = QSlider(Qt.Horizontal)
        self.er_slider.setRange(6, 140)
        self.er_slider.setToolTip("Eraser diameter (px)")
        self.er_slider.valueChanged.connect(lambda v: self.set_eraser_size(v, from_slider=True))
        er.addWidget(self.er_slider)
        s.body.addWidget(self.er_row)

        self.sel_row = QWidget()
        sr = QVBoxLayout(self.sel_row)
        sr.setContentsMargins(0, 0, 0, 0)
        self.sel_info = label("No image selected", wrap=True)
        self.sel_info.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
        sr.addWidget(self.sel_info)
        self.sel_delete = button("Remove image", "trash", kind="danger", icon_color=theme.DANGER)
        self.sel_delete.clicked.connect(lambda: self.canvas.delete_selected())
        sr.addWidget(self.sel_delete)
        s.body.addWidget(self.sel_row)

        self.grid_cb = QCheckBox("Show grid")
        self.grid_cb.setToolTip("Display a light grid on the board")
        self.grid_cb.toggled.connect(self._toggle_grid)
        s.body.addWidget(self.grid_cb)
        lay.addWidget(s)
        lay.addWidget(hsep())

        # zoom
        s = Section("ZOOM", "zoom")
        row = QHBoxLayout()
        zo = IconButton("zoom-out", "Zoom out (Ctrl+-)", size=36, icon_size=18)
        zi = IconButton("zoom-in", "Zoom in (Ctrl++)", size=36, icon_size=18)
        zr = IconButton("fit", "Fit board to screen (Ctrl+0)", size=36, icon_size=18)
        zo.clicked.connect(lambda: self.canvas.zoom_out())
        zi.clicked.connect(lambda: self.canvas.zoom_in())
        zr.clicked.connect(lambda: self.canvas.reset_view())
        self.zoom_label = label("100%")
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setStyleSheet(f"background:{theme.BG0}; border:1px solid {theme.BORDER};"
                                      "border-radius:8px; padding:6px; font-weight:700;")
        row.addWidget(zo)
        row.addWidget(self.zoom_label, 1)
        row.addWidget(zi)
        row.addWidget(zr)
        s.body.addLayout(row)
        lay.addWidget(s)
        lay.addWidget(hsep())

        # camera tracking
        s = Section("CAMERA TRACKING", "camera")
        self.preview = TrackingPreview()
        s.body.addWidget(self.preview)
        g = QGridLayout()
        g.setVerticalSpacing(6)
        rows = {}
        for i, k in enumerate(("Detection", "Confidence", "Processing", "Camera")):
            r, v = kv_row(k)
            s.body.addLayout(r)
            rows[k] = v
        self.track_vals = rows
        lay.addWidget(s)
        lay.addWidget(hsep())

        # pointer coordinates
        s = Section("POINTER", "target")
        rows = {}
        for k in ("Source", "Image (px)", "Board (px)", "Board (cm)", "Canvas"):
            r, v = kv_row(k)
            s.body.addLayout(r)
            rows[k] = v
        self.ptr_vals = rows
        lay.addWidget(s)
        lay.addStretch()
        return panel

    def _layout_area(self, e=None):
        w, h = self.area.width(), self.area.height()
        self.canvas.setGeometry(0, 0, w, h)
        db = self.draw_bar
        db.adjustSize()
        db.move(max(12, (w - db.width()) // 2), h - db.height() - 16)
        mb = self.mode_badge
        mb.adjustSize()
        mb.move((w - mb.width()) // 2, 16)
        for f in (db, mb):
            f.raise_()

    # ----------------------------------------------------------------- tools
    def select_tool(self, tool):
        self.canvas.set_tool(tool)
        self.tool_buttons[tool].setChecked(True)
        icon_name, desc, remote = TOOL_INFO[tool]
        self.prop_icon.setPixmap(icons.pixmap(icon_name, 20, theme.ACCENT_HI))
        self.prop_title.setText(TOOL_NAMES[tool])
        self.prop_desc.setText(desc)
        self.prop_remote.setText("Remote — " + remote)
        self.color_row.setVisible(tool == "pen")
        self.thick_row.setVisible(tool == "pen")
        self.er_row.setVisible(tool == "eraser")
        self.sel_row.setVisible(tool == "select")
        self._sync_draw_controls()
        self._compact_bar()
        self._on_mode(self.canvas.mode_text())

    def set_color(self, rgb):
        self.canvas.color = rgb
        if self.canvas.tool not in ("pen",):
            self.select_tool("pen")
        self._sync_draw_controls()

    def set_pen_size(self, s, from_slider=False):
        self.canvas.pen_size = s
        if not from_slider and self.canvas.tool != "pen":
            self.select_tool("pen")
        self._sync_draw_controls()

    def set_eraser_size(self, s, from_slider=False):
        self.canvas.eraser_size = s
        if not from_slider and self.canvas.tool != "eraser":
            self.select_tool("eraser")
        self._sync_draw_controls()

    def _sync_draw_controls(self):
        c = self.canvas
        for sw in self.swatches:
            sw.setChecked(sw.rgb == c.color)
        self.color_group.setExclusive(False)
        for b in self.pen_buttons:
            b.setChecked(b.value == c.pen_size)
        for b in self.er_buttons:
            b.setChecked(b.value == c.eraser_size)
        self.color_group.setExclusive(True)
        self.pen_group.setExclusive(any(b.isChecked() for b in self.pen_buttons))
        self.er_group.setExclusive(any(b.isChecked() for b in self.er_buttons))
        r, g, b = c.color
        self.color_preview.setStyleSheet(f"background: rgb({r},{g},{b}); border-radius: 11px;"
                                         f"border: 2px solid {theme.BORDER_HI};")
        self.color_hex.setText(f"#{r:02X}{g:02X}{b:02X}")
        for sl, val, lbl in ((self.thick_slider, c.pen_size, self.thick_val),
                             (self.er_slider, c.eraser_size, self.er_val)):
            sl.blockSignals(True)
            sl.setValue(int(val))
            sl.blockSignals(False)
            lbl.setText(f"{val:.0f} px")
        self.canvas.update()

    def _toggle_grid(self, on):
        self.canvas.show_grid = on
        self.canvas.update()

    def _toggle_panel(self):
        self._panel_user = not self.panel.isVisible()
        self.panel.setVisible(self._panel_user)

    def resizeEvent(self, e):
        # small screens: icons only in the toolbar; the details panel stays hidden unless asked for
        super().resizeEvent(e)
        w = self.width()
        compact = w < 1250
        for b in self._labelled:
            b.setText("" if compact else self._full_text[b])
        self.chips.setVisible(w >= 1400)
        if getattr(self, "_panel_user", None) is None:
            self.panel.setVisible(False)
        self._compact_bar()

    def _compact_bar(self):
        """Narrow canvas: only show the size presets of the active tool."""
        narrow = self.area.width() < 900
        tool = self.canvas.tool
        for b in self.pen_buttons:
            b.setVisible(not narrow or tool != "eraser")
        for b in self.er_buttons:
            b.setVisible(not narrow or tool == "eraser")
        self._layout_area()

    # ---------------------------------------------------------- live updates
    def _sync_history(self):
        d = self.canvas.doc
        for b in (self.btn_undo, self.bar_undo):
            b.setEnabled(d.can_undo())
        for b in (self.btn_redo, self.bar_redo):
            b.setEnabled(d.can_redo())
        self.dirty_dot.setText("● unsaved" if d.modified else "")

    def _sync_zoom(self, z):
        self.zoom_label.setText(f"{z * 100:.0f}%")

    def _sync_selection(self, it):
        if it is None:
            self.sel_info.setText("No image selected — click an image on the board.")
            self.sel_delete.setEnabled(False)
        else:
            self.sel_info.setText(f"{os.path.basename(it.path)}\n{it.w:.0f} × {it.h:.0f} px at ({it.x:.0f}, {it.y:.0f})")
            self.sel_delete.setEnabled(True)

    def _toggle_pen(self):
        if self.canvas.tool not in ("pen", "eraser"):
            self.select_tool("pen")
        self.canvas.set_pen_down(self.btn_pen.isChecked())

    def _sync_pen_button(self):
        down = self.canvas.pen_down
        self.btn_pen.setChecked(down)
        self.btn_pen.setText("Pen down" if down else "Pen up")
        self.btn_pen.setStyleSheet(f"QPushButton {{ background:{theme.SUCCESS}; color:white; "
                                   f"border-color:{theme.SUCCESS}; }}" if down else "")

    def _on_mode(self, text):
        if hasattr(self, "btn_pen"):
            self._sync_pen_button()
        tool = self.canvas.tool
        active = self.canvas.hand_drawing
        col = theme.SUCCESS if active else theme.ACCENT_HI
        self.mode_icon.setPixmap(icons.pixmap(TOOL_INFO[tool][0], 16, col))
        self.mode_text.setText(text)
        src = "Hand pointer" if self.ctrl.pointer_source == "hand" else "Mouse"
        self.mode_src.setText(f"·  {src}")
        self.mode_badge.adjustSize()
        self._layout_area()
        self.ctrl.mode_text = f"Whiteboard · {text} ({src.lower()})"
        self.ctrl.statusChanged.emit()

    def refresh_mode(self):
        self._on_mode(self.canvas.mode_text())

    def _on_canvas_pointer(self, d):
        self.ptr_vals["Canvas"].setText("—" if d is None else f"{d[0]:.0f}, {d[1]:.0f}")

    def _on_pointer_state(self, ptr):
        if not self.isVisible():
            return
        f = lambda v, n=0: "—" if v is None else f"{v[0]:.{n}f}, {v[1]:.{n}f}"
        self.ptr_vals["Source"].setText("Hand" if ptr.visible else ("Hand (off board)" if ptr.image_xy else "Mouse"))
        self.ptr_vals["Image (px)"].setText(f(ptr.image_xy))
        self.ptr_vals["Board (px)"].setText(f(ptr.board_xy))
        self.ptr_vals["Board (cm)"].setText(f(ptr.board_cm, 1))

    def _on_frame(self, frame, res):
        if not self.isVisible() or not self.panel.isVisible():
            return
        now = time.time()
        if now - self._last_frame_t < 1 / 20:      # preview at <= 20 fps
            return
        self._last_frame_t = now
        self.preview.result = res
        self.preview.set_frame(frame)
        v = self.track_vals
        v["Detection"].setText({"tracking": "Tracking", "lost": "Lost (hold)", "none": "Searching"}[res.status])
        v["Confidence"].setText(f"{res.confidence * 100:.0f}%")
        v["Processing"].setText(f"{res.process_ms:.1f} ms")

    def _sync_tracking_status(self):
        lvl, text, detail = self.ctrl.status_camera()
        self.track_vals["Camera"].setText(text + (f" · {detail}" if lvl == "ok" else ""))
        if not self.ctrl.camera_running:
            self.preview.clear()
            self.track_vals["Detection"].setText("—")

    def _on_calibration(self):
        cal = self.ctrl.calibration
        self.preview.corners = cal.image_corners if cal.valid else None

    def on_show(self):
        self.canvas.setFocus()

    # ------------------------------------------------------- hand / remote API
    def hand_hint(self, local_pos):
        return self.canvas.hand_hint()

    # ----------------------------------------------------------- file actions
    def _insert_image_at(self, x, y):
        path, _ = QFileDialog.getOpenFileName(self, "Insert image", "",
                                              "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if path:
            if self.canvas.add_image_file(path, x, y):
                self.toast.emit("Image inserted", "success")
                self.select_tool("select")
            else:
                self.toast.emit("Could not read this image", "error")

    def annotate_image(self, path):
        """Called by the viewer: put a slide on the board for annotation."""
        self.canvas.add_background_image(path)
        self.select_tool("pen")

    def confirm_clear(self):
        d = self.canvas.doc
        if not d.strokes and not d.images:
            self.toast.emit("The board is already empty", "info")
            return
        if ConfirmDialog.ask(self, "Clear the board?",
                             "All drawings and images on the board will be removed. "
                             "You can still undo this with Ctrl+Z.", ok="Clear board"):
            self.canvas.clear()
            self.toast.emit("Board cleared", "success")

    def _session_name(self):
        return self.session_edit.text().strip() or "Untitled lesson"

    def save_session(self):
        os.makedirs(cfg.SESSIONS_DIR, exist_ok=True)
        path = self.session_path
        if not path:
            safe = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in self._session_name())
            path, _ = QFileDialog.getSaveFileName(self, "Save session",
                                                  os.path.join(cfg.SESSIONS_DIR, safe + ".sbs.json"),
                                                  "SMART BOARD session (*.sbs.json *.json)")
            if not path:
                return
        try:
            self.canvas.doc.save(path, self._session_name())
            self.canvas.export_image().save(os.path.splitext(path)[0] + ".png")
            self.session_path = path
            self._sync_history()
            self.toast.emit(f"Session saved — {os.path.basename(path)}", "success")
        except OSError as e:
            self.toast.emit(f"Save failed: {e}", "error")

    def open_session(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open session", cfg.SESSIONS_DIR,
                                              "SMART BOARD session (*.sbs.json *.json)")
        if not path:
            return
        try:
            doc = Document(1920, 1080)
            name = doc.load(path)
            self.canvas.set_document(doc)
            self.session_edit.setText(name or os.path.basename(path))
            self.session_path = path
            self.toast.emit("Session opened", "success")
        except (OSError, ValueError, KeyError) as e:
            self.toast.emit(f"Cannot open session: {e}", "error")

    def new_session(self):
        if not self._confirm_discard():
            return
        self.canvas.set_document(Document(1920, 1080))
        self.session_edit.setText("Untitled lesson")
        self.session_path = None
        self.canvas.reset_view()
        self.toast.emit("New session started", "info")

    def _confirm_discard(self):
        if not self.canvas.doc.modified:
            return True
        return ConfirmDialog.ask(self, "Discard unsaved changes?",
                                 "The current board has changes that are not saved.",
                                 ok="Discard changes")

    def export_png(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export board", os.path.join(
            cfg.SESSIONS_DIR, self._session_name() + ".png"), "PNG image (*.png)")
        if path:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            if self.canvas.export_image().save(path):
                self.toast.emit("Board exported as PNG", "success")
            else:
                self.toast.emit("Export failed", "error")

    def set_fullscreen_icon(self, full):
        self.btn_full.set_icon_name("minimize" if full else "maximize")
        self.btn_full.setToolTip("Exit fullscreen (F11 / Esc)" if full else "Fullscreen (F11)")
