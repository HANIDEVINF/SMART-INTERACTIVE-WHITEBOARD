"""Own implementations of the core image-processing steps (vectorised NumPy).

Pipeline used by the laser detector:
    BGR frame -> red mask (with HSV conversion) -> opening -> closing
              -> connected components -> moments (area, bbox, centroid)
"""
from dataclasses import dataclass
import numpy as np


# ---------------------------------------------------------------- colour conversion
def bgr_to_hsv(bgr):
    """BGR uint8 image (H,W,3) -> HSV uint8 image, OpenCV convention (H 0..179, S,V 0..255).

    V = max(B,G,R);  S = 255*(V-min)/V;  hue depends on which channel is the maximum:
        max = R : 60*(G-B)/d          max = G : 120 + 60*(B-R)/d        max = B : 240 + 60*(R-G)/d
    where d = V - min. The angle (degrees) is wrapped to [0,360) then halved to fit in uint8.
    """
    f = bgr.astype(np.float32)
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    v = np.maximum(np.maximum(b, g), r)
    d = v - np.minimum(np.minimum(b, g), r)
    s = np.where(v > 0, 255.0 * d / np.maximum(v, 1e-6), 0.0)
    safe_d = np.where(d == 0, 1.0, d)            # avoid division by zero for grey pixels
    h = np.zeros_like(v)
    is_r = (v == r) & (d > 0)
    is_g = (v == g) & (d > 0) & ~is_r
    is_b = (d > 0) & ~is_r & ~is_g
    h[is_r] = 60.0 * (g - b)[is_r] / safe_d[is_r]
    h[is_g] = 120.0 + 60.0 * (b - r)[is_g] / safe_d[is_g]
    h[is_b] = 240.0 + 60.0 * (r - g)[is_b] / safe_d[is_b]
    h = np.mod(h, 360.0) / 2.0
    out = np.stack([np.rint(h) % 180, np.rint(s), v], axis=-1)
    return np.clip(out, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- thresholding
def red_mask(bgr, cfg):
    """Boolean mask of 'laser-red' pixels.

    Speed trick: a white board is bright everywhere, so converting the whole frame to HSV is wasteful.
    A cheap integer pre-filter keeps only pixels that are bright AND saturated enough
    ((max-min)*255 >= sat_min*max is the same test as S >= sat_min). The full HSV conversion
    then runs only on those few candidate pixels.
    """
    # max/min over the channel axis on the raw uint8 data (fast), then widen only the 2-D results
    mx = np.maximum(np.maximum(bgr[..., 0], bgr[..., 1]), bgr[..., 2]).astype(np.int32)
    mn = np.minimum(np.minimum(bgr[..., 0], bgr[..., 1]), bgr[..., 2]).astype(np.int32)
    cand = (mx >= cfg.val_min) & ((mx - mn) * 255 >= cfg.sat_min * mx)
    mask = np.zeros(mx.shape, dtype=bool)
    if not cand.any():
        return mask
    pix = bgr[cand].reshape(-1, 1, 3)                 # (N,1,3) list of candidate pixels
    hsv = bgr_to_hsv(pix)[:, 0, :]
    h = hsv[:, 0]
    # red wraps around the hue circle: two ranges combined with OR
    hue_ok = (h <= cfg.hue_low_max) | (h >= cfg.hue_high_min)
    mask[cand] = hue_ok & (hsv[:, 1] >= cfg.sat_min) & (hsv[:, 2] >= cfg.val_min)
    return mask


# ---------------------------------------------------------------- morphology
def _reduce_1d(mask, k, axis, op):
    """Combine k shifted copies of the mask along one axis with a logical op (AND / OR)."""
    r = k // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r, r)
    p = np.pad(mask, pad, constant_values=False)
    n = mask.shape[axis]
    out = None
    for i in range(k):
        sl = [slice(None), slice(None)]
        sl[axis] = slice(i, i + n)
        part = p[tuple(sl)]
        out = part.copy() if out is None else op(out, part)
    return out


def erode(mask, k):
    """A pixel survives only if ALL pixels of its k x k neighbourhood are set (AND)."""
    return _reduce_1d(_reduce_1d(mask, k, 1, np.logical_and), k, 0, np.logical_and)


def dilate(mask, k):
    """A pixel is set if ANY pixel of its k x k neighbourhood is set (OR)."""
    return _reduce_1d(_reduce_1d(mask, k, 1, np.logical_or), k, 0, np.logical_or)


def opening(mask, k):
    """erode then dilate: deletes specks smaller than k, keeps bigger shapes."""
    return dilate(erode(mask, k), k)


def closing(mask, k):
    """dilate then erode: fills small holes (e.g. the white core of a saturated laser dot)."""
    return erode(dilate(mask, k), k)


# ---------------------------------------------------------------- blobs and moments
@dataclass
class Blob:
    area: int
    x_min: int
    y_min: int
    x_max: int
    y_max: int
    cx: float
    cy: float
    pixels: np.ndarray   # (N,2) array of (x,y)


def find_blobs(mask):
    """8-connected component labelling by flood fill. Intended for SMALL masks (few pixels set)."""
    ys, xs = np.nonzero(mask)
    remaining = set(zip(xs.tolist(), ys.tolist()))
    blobs = []
    while remaining:
        seed = remaining.pop()
        stack, pts = [seed], [seed]
        while stack:
            x, y = stack.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (x + dx, y + dy)
                    if n in remaining:
                        remaining.remove(n)
                        stack.append(n)
                        pts.append(n)
        blobs.append(make_blob(np.array(pts)))
    return blobs


def make_blob(pts):
    """Spatial moments of a binary blob: m00 = area, m10 = sum(x), m01 = sum(y).
    Centroid = (m10/m00, m01/m00). The bounding box is the min/max of the coordinates."""
    m00 = len(pts)
    m10 = pts[:, 0].sum()
    m01 = pts[:, 1].sum()
    return Blob(area=int(m00),
                x_min=int(pts[:, 0].min()), y_min=int(pts[:, 1].min()),
                x_max=int(pts[:, 0].max()), y_max=int(pts[:, 1].max()),
                cx=float(m10 / m00), cy=float(m01 / m00), pixels=pts)
