"""Our own drawing primitives (pure NumPy, no cv2.circle)."""
import math
import numpy as np


def draw_disc(img, cx, cy, r, color):
    """Fill a disc in-place. Only the bounding square of the disc is touched (fast)."""
    h, w = img.shape[:2]
    x0, x1 = max(math.floor(cx - r), 0), min(math.ceil(cx + r) + 1, w)
    y0, y1 = max(math.floor(cy - r), 0), min(math.ceil(cy + r) + 1, h)
    if x0 >= x1 or y0 >= y1:
        return  # completely outside the image
    ys, xs = np.ogrid[y0:y1, x0:x1]                 # column/row coordinate grids (broadcast)
    inside = (xs - cx) ** 2 + (ys - cy) ** 2 <= r * r  # boolean mask: distance to centre <= r
    img[y0:y1, x0:x1][inside] = color                # boolean-mask assignment
