"""Central configuration. Every tunable number lives here (no magic numbers elsewhere)."""
from dataclasses import dataclass, field


@dataclass
class CameraConfig:
    index: int = 0          # webcam index (0 = default camera, 1 = second camera...)
    width: int = 640        # requested capture width
    height: int = 480       # requested capture height
    fps: int = 30


@dataclass
class LaserConfig:
    # OpenCV convention: H in [0,179], S and V in [0,255].
    # Red sits on BOTH ends of the hue circle, so we accept H<=hue_low_max OR H>=hue_high_min.
    hue_low_max: int = 10
    hue_high_min: int = 170
    sat_min: int = 100      # reject whitish / pale pixels
    val_min: int = 150      # reject dark pixels
    open_kernel: int = 3    # morphological opening size (removes isolated noise pixels)
    close_kernel: int = 5   # morphological closing size (fills the hole of a saturated core)
    min_area: int = 4       # blob area limits, in pixels
    max_area: int = 400
    min_fill: float = 0.45  # area / bounding-box area (a disc gives ~0.78)
    max_aspect: float = 2.5  # bbox width/height ratio allowed (1 = square)
    max_foreground: int = 6000  # if more red pixels than this, the frame is "too red": give up


@dataclass
class SmootherConfig:
    alpha: float = 0.5          # EMA weight of the NEW measurement (1 = no smoothing)
    hold_seconds: float = 0.5   # keep last position this long after the dot disappears


@dataclass
class AppConfig:
    camera: CameraConfig = field(default_factory=CameraConfig)
    laser: LaserConfig = field(default_factory=LaserConfig)
    smoother: SmootherConfig = field(default_factory=SmootherConfig)
