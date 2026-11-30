"""Tests for the drawing canvas: strokes, undo/redo, clear, export."""

import numpy as np
import pygame
import pytest

from interface.drawing import DrawingCanvas, _hex_to_rgba

RED = _hex_to_rgba("#e53935")
BLUE = _hex_to_rgba("#1e88e5")


@pytest.fixture
def canvas():
    return DrawingCanvas(200, 200, history_limit=10)


def test_stroke_draws_on_layer(canvas):
    canvas.begin_stroke((10, 10), RED, 4)
    canvas.extend_stroke((100, 10))
    canvas.end_stroke()
    assert canvas.layer[10, 50, 3] > 0
    # Nothing drawn far away.
    assert canvas.layer[150, 150, 3] == 0


def test_stroke_breaks_on_end(canvas):
    canvas.begin_stroke((10, 10), RED, 4)
    canvas.extend_stroke((50, 10))
    canvas.end_stroke()
    canvas.begin_stroke((150, 150), RED, 4)
    canvas.extend_stroke((190, 190))
    canvas.end_stroke()
    # The two strokes must not be connected.
    assert canvas.layer[80, 80, 3] == 0


def test_undo_redo(canvas):
    canvas.begin_stroke((10, 10), RED, 4)
    canvas.extend_stroke((100, 10))
    canvas.end_stroke()
    assert canvas.layer[10, 50, 3] > 0

    assert canvas.undo() is True
    assert canvas.layer[10, 50, 3] == 0  # layer rebuilt without the stroke

    assert canvas.redo() is True
    assert canvas.layer[10, 50, 3] > 0


def test_undo_empty_returns_false(canvas):
    assert canvas.undo() is False
    assert canvas.redo() is False


def test_clear(canvas):
    canvas.begin_stroke((10, 10), RED, 4)
    canvas.extend_stroke((100, 100))
    canvas.end_stroke()
    canvas.clear()
    assert canvas.layer[..., 3].max() == 0
    assert canvas.strokes == []


def test_history_limit(canvas):
    for i in range(15):
        canvas.begin_stroke((10 + i, 10), RED, 2)
        canvas.extend_stroke((50 + i, 50))
        canvas.end_stroke()
    assert len(canvas.strokes) <= canvas.history_limit


def test_export_png(canvas, tmp_path):
    canvas.begin_stroke((10, 10), RED, 6)
    canvas.extend_stroke((150, 150))
    canvas.end_stroke()
    out = tmp_path / "annotations.png"
    assert canvas.export(out) is True
    assert out.exists() and out.stat().st_size > 0
    # The saved file must be a valid PNG loadable by pygame.
    surf = pygame.image.load(str(out))
    assert surf.get_size() == (200, 200)


def test_two_colors(canvas):
    canvas.begin_stroke((10, 10), RED, 4)
    canvas.extend_stroke((100, 10))
    canvas.end_stroke()
    canvas.begin_stroke((10, 50), BLUE, 4)
    canvas.extend_stroke((100, 50))
    canvas.end_stroke()
    # Red stroke: R channel high, B low. Blue stroke: opposite.
    assert canvas.layer[10, 50, 0] > 200   # red channel of red stroke
    assert canvas.layer[50, 50, 2] > 200   # blue channel of blue stroke


# --- regression + new tools ---------------------------------------------------

from interface.drawing import shape_points  # noqa: E402

RED = (255, 0, 0, 255)


def _stroke(canvas, a, b, color=RED, t=6, erase=False):
    canvas.begin_stroke(a, color, t, erase=erase)
    canvas.extend_stroke(b)
    canvas.end_stroke()


def test_old_strokes_survive_undo_after_history_limit():
    """Regression: strokes dropped from the undo history used to vanish
    from the canvas on the next undo, because the layer was rebuilt from
    the remaining strokes only."""
    c = DrawingCanvas(200, 100, history_limit=3)
    _stroke(c, (10, 10), (60, 10))                 # will fall out of history
    for k in range(4):
        _stroke(c, (10, 30 + 10 * k), (60, 30 + 10 * k))
    assert len(c.strokes) == 3
    assert c.layer[10, 30, 3] > 0                  # old ink is there
    c.undo()                                       # triggers _rebuild
    assert c.layer[10, 30, 3] > 0                  # ...and still there
    c.clear()
    assert c.layer[..., 3].max() == 0 and c.base[..., 3].max() == 0


def test_eraser_removes_ink_and_is_undoable():
    c = DrawingCanvas(200, 100)
    _stroke(c, (10, 50), (190, 50), t=8)
    assert c.layer[50, 100, 3] > 0
    _stroke(c, (90, 50), (110, 50), t=12, erase=True)
    assert c.layer[50, 100, 3] == 0                # hole in the line
    assert c.layer[50, 30, 3] > 0                  # rest untouched
    c.undo()                                       # undo the erase
    assert c.layer[50, 100, 3] > 0


def test_shape_points():
    assert shape_points("line", (0, 0), (10, 5)) == [(0, 0), (10, 5)]
    r = shape_points("rect", (0, 0), (10, 5))
    assert r[0] == r[-1] and len(r) == 5
    o = shape_points("oval", (0, 0), (20, 10))
    xs, ys = [p[0] for p in o], [p[1] for p in o]
    assert min(xs) == pytest.approx(0, abs=1e-6)
    assert max(xs) == pytest.approx(20, abs=1e-6)
    assert max(ys) == pytest.approx(10, abs=1e-6)
    with pytest.raises(ValueError):
        shape_points("star", (0, 0), (1, 1))
