"""Low-level image operations implemented by hand with NumPy.

The project statement asks to re-implement the essential processing steps
instead of calling ready-made OpenCV functions. Every function here works on
plain NumPy arrays (H x W x 3 uint8 BGR images, or H x W boolean masks).

Vectorised NumPy expressions are used for speed, but each operation is written
explicitly (formulas, neighbourhood logic, run-length labelling ...).
"""
from __future__ import annotations

import numpy as np


# ---------------------------------------------------------------------------
# Resolution reduction
# ---------------------------------------------------------------------------
def downscale(img: np.ndarray, factor: int) -> np.ndarray:
    """Reduce resolution by averaging non-overlapping factor x factor blocks.

    Block averaging is a simple low-pass filter: it lowers the processing cost
    (factor^2 fewer pixels) and already removes part of the sensor noise.
    """
    if factor <= 1:
        return img.astype(np.float32)
    h, w = img.shape[:2]
    h2, w2 = h // factor, w // factor
    img = img[: h2 * factor, : w2 * factor].astype(np.float32)
    if img.ndim == 3:
        return img.reshape(h2, factor, w2, factor, img.shape[2]).mean(axis=(1, 3))
    return img.reshape(h2, factor, w2, factor).mean(axis=(1, 3))


# ---------------------------------------------------------------------------
# Colour conversions (OpenCV images are stored as B, G, R)
# ---------------------------------------------------------------------------
def bgr_to_gray(img: np.ndarray) -> np.ndarray:
    """Luminance Y = 0.299 R + 0.587 G + 0.114 B (ITU-R BT.601)."""
    b, g, r = img[..., 0], img[..., 1], img[..., 2]
    return 0.299 * r + 0.587 * g + 0.114 * b


def bgr_to_ycrcb(img: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Convert to Y, Cr, Cb (BT.601, 8-bit offset 128).

    Skin colour is well clustered in the (Cr, Cb) chrominance plane and is
    much less sensitive to illumination than in RGB, because the brightness
    is isolated in Y.
    """
    b = img[..., 0].astype(np.float32)
    g = img[..., 1].astype(np.float32)
    r = img[..., 2].astype(np.float32)
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cr = (r - y) * 0.713 + 128.0
    cb = (b - y) * 0.564 + 128.0
    return y, cr, cb


def bgr_to_hsv(img: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Convert to H (0-180, OpenCV convention), S (0-255), V (0-255)."""
    f = img.astype(np.float32) / 255.0
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    vmax = np.maximum(np.maximum(r, g), b)
    vmin = np.minimum(np.minimum(r, g), b)
    delta = vmax - vmin
    safe = np.where(delta == 0, 1.0, delta)

    h = np.zeros_like(vmax)
    mask_r = (vmax == r) & (delta > 0)
    mask_g = (vmax == g) & (delta > 0) & ~mask_r
    mask_b = (vmax == b) & (delta > 0) & ~mask_r & ~mask_g
    h[mask_r] = (60.0 * ((g - b) / safe))[mask_r] % 360.0
    h[mask_g] = (60.0 * ((b - r) / safe) + 120.0)[mask_g]
    h[mask_b] = (60.0 * ((r - g) / safe) + 240.0)[mask_b]

    s = np.where(vmax == 0, 0.0, delta / np.where(vmax == 0, 1.0, vmax))
    return h / 2.0, s * 255.0, vmax * 255.0


# ---------------------------------------------------------------------------
# Thresholding / segmentation
# ---------------------------------------------------------------------------
def in_range(channel: np.ndarray, low: float, high: float) -> np.ndarray:
    """Binary threshold: True where low <= value <= high."""
    return (channel >= low) & (channel <= high)


def hue_in_range(h: np.ndarray, low: float, high: float) -> np.ndarray:
    """Hue is circular (0 == 180): a range with low > high wraps around."""
    if low <= high:
        return (h >= low) & (h <= high)
    return (h >= low) | (h <= high)


def otsu_threshold(gray: np.ndarray) -> float:
    """Otsu's method: choose the threshold maximising between-class variance.

    Computed from the 256-bin histogram with cumulative sums.
    """
    g = np.clip(gray, 0, 255).astype(np.uint8).ravel()
    hist = np.bincount(g, minlength=256).astype(np.float64)
    total = hist.sum()
    if total == 0:
        return 127.0
    p = hist / total
    omega = np.cumsum(p)                      # class-0 probability
    mu = np.cumsum(p * np.arange(256))        # class-0 cumulative mean
    mu_t = mu[-1]
    denom = omega * (1.0 - omega)
    denom[denom == 0] = np.nan
    sigma_b = (mu_t * omega - mu) ** 2 / denom
    return float(np.nanargmax(sigma_b))


# ---------------------------------------------------------------------------
# Mathematical morphology (noise reduction)
# ---------------------------------------------------------------------------
def _shifts(mask: np.ndarray, r: int):
    """Yield every shifted copy of mask for a (2r+1)x(2r+1) square element."""
    h, w = mask.shape
    padded = np.pad(mask, r, mode="constant", constant_values=False)
    for dy in range(2 * r + 1):
        for dx in range(2 * r + 1):
            yield padded[dy : dy + h, dx : dx + w]


def erode(mask: np.ndarray, r: int = 1) -> np.ndarray:
    """Erosion: a pixel survives only if its whole neighbourhood is True."""
    if r <= 0:
        return mask.copy()
    out = np.ones_like(mask, dtype=bool)
    for s in _shifts(mask, r):
        out &= s
    return out


def dilate(mask: np.ndarray, r: int = 1) -> np.ndarray:
    """Dilation: a pixel becomes True if any neighbour is True."""
    if r <= 0:
        return mask.copy()
    out = np.zeros_like(mask, dtype=bool)
    for s in _shifts(mask, r):
        out |= s
    return out


def opening(mask: np.ndarray, r: int = 1) -> np.ndarray:
    """Erosion then dilation: removes isolated false-positive pixels."""
    return dilate(erode(mask, r), r)


def closing(mask: np.ndarray, r: int = 1) -> np.ndarray:
    """Dilation then erosion: fills small holes inside the hand blob."""
    return erode(dilate(mask, r), r)


# ---------------------------------------------------------------------------
# Connected components (run-length labelling + union-find)
# ---------------------------------------------------------------------------
class Component:
    """A connected blob of True pixels, with its geometric measurements."""

    __slots__ = ("area", "cx", "cy", "x0", "y0", "x1", "y1", "top", "runs")

    def __init__(self):
        self.area = 0
        self.cx = 0.0          # centroid x (first-order moment / area)
        self.cy = 0.0
        self.x0 = self.y0 = 10 ** 9   # bounding box
        self.x1 = self.y1 = -1
        self.top = (0, 0)      # top-most pixel (fingertip / pointer tip)
        self.runs: list[tuple[int, int, int]] = []


def connected_components(mask: np.ndarray, min_area: int = 1) -> list[Component]:
    """Label 8-connected components of a binary mask.

    Algorithm
    1. Each row is encoded as horizontal runs [c0, c1) of True pixels
       (found with a difference of the padded row).
    2. Runs of consecutive rows that overlap (8-connectivity: columns may
       touch diagonally) are merged with a union-find structure.
    3. For each final component, area, centroid, bounding box and top-most
       point are accumulated from its runs.

    Working on runs instead of pixels keeps the Python loop short.
    """
    h, w = mask.shape
    if not mask.any():
        return []
    padded = np.zeros((h, w + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    d = np.diff(padded, axis=1)
    sr, sc = np.nonzero(d == 1)     # run starts (row-major order)
    _, ec = np.nonzero(d == -1)     # run ends (exclusive), same order
    n = len(sr)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # index of first run of every row
    row_start = np.searchsorted(sr, np.arange(h + 1))
    for y in range(1, h):
        a0, a1 = row_start[y - 1], row_start[y]       # previous row's runs
        b0, b1 = row_start[y], row_start[y + 1]       # current row's runs
        i, j = a0, b0
        while i < a1 and j < b1:
            # overlap test with 8-connectivity
            if sc[j] <= ec[i] and sc[i] <= ec[j]:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri
            # advance the run that ends first
            if ec[i] < ec[j]:
                i += 1
            else:
                j += 1

    comps: dict[int, Component] = {}
    sums: dict[int, list[float]] = {}
    for k in range(n):
        root = find(k)
        c = comps.get(root)
        if c is None:
            c = comps[root] = Component()
            sums[root] = [0.0, 0.0]
        y, c0, c1 = int(sr[k]), int(sc[k]), int(ec[k])
        length = c1 - c0
        c.area += length
        s = sums[root]
        s[0] += (c0 + c1 - 1) * length / 2.0     # sum of x over the run
        s[1] += y * length                         # sum of y over the run
        if y < c.y0:
            c.y0 = y
            c.top = ((c0 + c1 - 1) / 2.0, y)
        c.y1 = max(c.y1, y)
        c.x0 = min(c.x0, c0)
        c.x1 = max(c.x1, c1 - 1)
        c.runs.append((y, c0, c1))

    out = []
    for root, c in comps.items():
        if c.area < min_area:
            continue
        c.cx = sums[root][0] / c.area
        c.cy = sums[root][1] / c.area
        out.append(c)
    out.sort(key=lambda c: c.area, reverse=True)
    return out


def convex_polygon_mask(shape: tuple[int, int], poly: np.ndarray) -> np.ndarray:
    """Boolean mask of the pixels inside a convex polygon.

    A point is inside if it lies on the same side of every edge (sign of the
    2-D cross product edge x (point - vertex)).
    """
    h, w = shape
    ys, xs = np.mgrid[0:h, 0:w]
    inside_pos = np.ones((h, w), dtype=bool)
    inside_neg = np.ones((h, w), dtype=bool)
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cross = (x1 - x0) * (ys - y0) - (y1 - y0) * (xs - x0)
        inside_pos &= cross >= 0
        inside_neg &= cross <= 0
    return inside_pos | inside_neg
