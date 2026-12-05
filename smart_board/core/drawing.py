"""Drawing engine: hand-written rasteriser, document model and undo / redo.

The ink is stored in an RGBA NumPy array (``InkLayer``) the size of the board
document. Images placed on the board are kept as separate items under the ink,
so erasing never damages the teaching content.

Drawing primitives (written by hand)
* brush stamp : anti-aliased disc, alpha = clamp(radius + 0.5 - distance)
* line        : DDA interpolation between two points, one stamp every
                ~1/3 radius so the stroke is continuous at any speed
* pen         : alpha = max(old, stamp), colour blended toward the pen colour
* eraser      : alpha = old * (1 - stamp)
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

import numpy as np


# ---------------------------------------------------------------------------
# Raster layer
# ---------------------------------------------------------------------------
_STAMPS: dict[float, np.ndarray] = {}


def brush_stamp(radius: float) -> np.ndarray:
    """Anti-aliased disc mask (float32, values 0..1)."""
    r = round(max(0.5, radius) * 2) / 2
    s = _STAMPS.get(r)
    if s is None:
        n = int(math.ceil(r)) + 1
        ys, xs = np.mgrid[-n : n + 1, -n : n + 1]
        dist = np.sqrt(xs * xs + ys * ys)
        s = np.clip(r + 0.5 - dist, 0.0, 1.0).astype(np.float32)
        _STAMPS[r] = s
    return s


class InkLayer:
    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.rgba = np.zeros((height, width, 4), dtype=np.uint8)

    def clear(self):
        self.rgba[:] = 0

    def stamp(self, x: float, y: float, color, radius: float, erase: bool = False):
        """Apply one brush stamp centred on (x, y). Returns the dirty rect."""
        st = brush_stamp(radius)
        n = st.shape[0] // 2
        cx, cy = int(round(x)), int(round(y))
        x0, y0, x1, y1 = cx - n, cy - n, cx + n + 1, cy + n + 1
        # clip to the layer
        sx0, sy0 = max(0, -x0), max(0, -y0)
        x0c, y0c = max(0, x0), max(0, y0)
        x1c, y1c = min(self.width, x1), min(self.height, y1)
        if x0c >= x1c or y0c >= y1c:
            return None
        a = st[sy0 : sy0 + (y1c - y0c), sx0 : sx0 + (x1c - x0c)]
        reg = self.rgba[y0c:y1c, x0c:x1c]
        old_a = reg[..., 3].astype(np.float32) / 255.0
        if erase:
            reg[..., 3] = (old_a * (1.0 - a) * 255.0 + 0.5).astype(np.uint8)
        else:
            c = np.asarray(color[:3], dtype=np.float32)
            rgb = reg[..., :3].astype(np.float32)
            t = a[..., None]
            rgb = np.where(old_a[..., None] <= 0.0, c, rgb + (c - rgb) * t)
            reg[..., :3] = (rgb + 0.5).astype(np.uint8)
            reg[..., 3] = (np.maximum(old_a, a) * 255.0 + 0.5).astype(np.uint8)
        return (x0c, y0c, x1c, y1c)

    def line(self, p0, p1, color, radius: float, erase: bool = False):
        """Draw a thick segment p0 -> p1 by DDA interpolation of stamps."""
        (xa, ya), (xb, yb) = p0, p1
        length = math.hypot(xb - xa, yb - ya)
        step = max(0.75, radius * 0.33)
        n = max(1, int(length / step))
        for i in range(1, n + 1):
            t = i / n
            self.stamp(xa + (xb - xa) * t, ya + (yb - ya) * t, color, radius, erase)
        pad = int(radius) + 3
        return (int(min(xa, xb)) - pad, int(min(ya, yb)) - pad,
                int(max(xa, xb)) + pad, int(max(ya, yb)) + pad)

    def draw_stroke(self, stroke: "Stroke"):
        pts = stroke.points
        if not pts:
            return
        self.stamp(pts[0][0], pts[0][1], stroke.color, stroke.width / 2, stroke.erase)
        for a, b in zip(pts, pts[1:]):
            self.line(a, b, stroke.color, stroke.width / 2, stroke.erase)


# ---------------------------------------------------------------------------
# Document model
# ---------------------------------------------------------------------------
@dataclass
class Stroke:
    points: list = field(default_factory=list)      # [(x, y), ...] board doc coords
    color: tuple = (17, 24, 39)
    width: float = 4.0
    erase: bool = False

    def to_dict(self):
        return {"points": [[round(x, 1), round(y, 1)] for x, y in self.points],
                "color": list(self.color), "width": self.width, "erase": self.erase}

    @classmethod
    def from_dict(cls, d):
        return cls([tuple(p) for p in d["points"]], tuple(d["color"]), float(d["width"]), bool(d["erase"]))


@dataclass
class ImageItem:
    path: str
    x: float
    y: float
    w: float
    h: float

    def contains(self, px, py) -> bool:
        return self.x <= px <= self.x + self.w and self.y <= py <= self.y + self.h

    def to_dict(self):
        return dict(self.__dict__)


class Document:
    """Board content (images + ink) with an undo / redo command history."""

    def __init__(self, width: int = 1920, height: int = 1080):
        self.width, self.height = width, height
        self.ink = InkLayer(width, height)
        self.strokes: list[Stroke] = []
        self.images: list[ImageItem] = []
        self._undo: list[tuple] = []
        self._redo: list[tuple] = []
        self.modified = False
        self._current: Stroke | None = None

    # -- strokes (live drawing) -------------------------------------------
    def begin_stroke(self, x, y, color, width, erase=False):
        self._current = Stroke([(x, y)], tuple(color), float(width), erase)
        self.ink.stamp(x, y, color, width / 2, erase)

    def extend_stroke(self, x, y):
        s = self._current
        if s is None:
            return None
        last = s.points[-1]
        if math.hypot(x - last[0], y - last[1]) < 0.8:
            return None
        s.points.append((x, y))
        return self.ink.line(last, (x, y), s.color, s.width / 2, s.erase)

    def end_stroke(self):
        s, self._current = self._current, None
        if s is None:
            return
        self.strokes.append(s)
        self._push(("stroke", s))

    @property
    def drawing(self) -> bool:
        return self._current is not None

    # -- images ------------------------------------------------------------
    def add_image(self, item: ImageItem):
        self.images.append(item)
        self._push(("add_image", item))

    def move_image(self, item: ImageItem, old_xy, new_xy):
        if old_xy != new_xy:
            self._push(("move_image", item, old_xy, new_xy))

    def remove_image(self, item: ImageItem):
        idx = self.images.index(item)
        self.images.pop(idx)
        self._push(("remove_image", item, idx))

    def image_at(self, x, y) -> ImageItem | None:
        for it in reversed(self.images):
            if it.contains(x, y):
                return it
        return None

    # -- clear ---------------------------------------------------------------
    def clear(self, include_images=False):
        if not self.strokes and not (include_images and self.images):
            return
        state = (list(self.strokes), list(self.images))
        self.strokes = []
        if include_images:
            self.images = []
        self.ink.clear()
        self._push(("clear", state))

    # -- history -------------------------------------------------------------
    def _push(self, cmd):
        self._undo.append(cmd)
        self._redo.clear()
        self.modified = True

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        if not self._undo:
            return
        cmd = self._undo.pop()
        kind = cmd[0]
        if kind == "stroke":
            self.strokes.remove(cmd[1])
            self.rerender()
        elif kind == "add_image":
            self.images.remove(cmd[1])
        elif kind == "move_image":
            cmd[1].x, cmd[1].y = cmd[2]
        elif kind == "remove_image":
            self.images.insert(cmd[2], cmd[1])
        elif kind == "clear":
            cur = (self.strokes, self.images)
            self.strokes, self.images = list(cmd[1][0]), list(cmd[1][1])
            cmd = ("clear", cur, cmd[1])
            self.rerender()
        self._redo.append(cmd)
        self.modified = True

    def redo(self):
        if not self._redo:
            return
        cmd = self._redo.pop()
        kind = cmd[0]
        if kind == "stroke":
            self.strokes.append(cmd[1])
            self.ink.draw_stroke(cmd[1])
        elif kind == "add_image":
            self.images.append(cmd[1])
        elif kind == "move_image":
            cmd[1].x, cmd[1].y = cmd[3]
        elif kind == "remove_image":
            self.images.remove(cmd[1])
        elif kind == "clear":
            before = cmd[2]
            self.strokes, self.images = list(cmd[1][0]), list(cmd[1][1])
            cmd = ("clear", before)
            self.rerender()
        self._undo.append(cmd)
        self.modified = True

    def rerender(self):
        """Redraw the ink layer from the stroke list (after undo / load)."""
        self.ink.clear()
        for s in self.strokes:
            self.ink.draw_stroke(s)

    # -- persistence ---------------------------------------------------------
    def to_dict(self, name=""):
        return {"format": "smartboard-session", "version": 1, "name": name,
                "size": [self.width, self.height],
                "strokes": [s.to_dict() for s in self.strokes],
                "images": [i.to_dict() for i in self.images]}

    def save(self, path, name=""):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(name), f)
        self.modified = False

    def load(self, path) -> str:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("format") != "smartboard-session":
            raise ValueError("not a SMART BOARD session file")
        self.strokes = [Stroke.from_dict(s) for s in d.get("strokes", [])]
        self.images = [ImageItem(**i) for i in d.get("images", []) if os.path.exists(i["path"])]
        self._undo.clear()
        self._redo.clear()
        self.rerender()
        self.modified = False
        return d.get("name", "")
