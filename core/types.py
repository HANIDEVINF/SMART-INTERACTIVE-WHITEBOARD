"""Small data contracts shared by all modules."""
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Status(str, Enum):
    TRACKING = "TRACKING"   # fresh valid measurement
    HELD = "HELD"           # no measurement, last position kept temporarily
    LOST = "LOST"           # nothing known


@dataclass
class PointerState:
    x: Optional[float]      # camera pixel coordinates (None when LOST)
    y: Optional[float]
    confidence: float       # 0..1
    status: Status
    timestamp: float        # seconds
