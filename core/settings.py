"""Persistent settings stored as JSON next to the application."""
from __future__ import annotations

import copy
import json
import os

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(APP_DIR, "config")
SETTINGS_PATH = os.path.join(CONFIG_DIR, "settings.json")
CALIBRATION_PATH = os.path.join(CONFIG_DIR, "calibration.json")
SESSIONS_DIR = os.path.join(APP_DIR, "sessions")
ASSETS_DIR = os.path.join(APP_DIR, "assets")

DEFAULTS = {
    "camera": {"source": "0", "width": 640, "height": 480, "mirror": False, "autostart": True},
    "detection": {},                 # DetectionParams fields (defaults in detection.py)
    "remote": {},                    # bindings (defaults in remote.py)
    "mouse_simulates_remote": True,  # no remote yet: mouse buttons = Next / Previous
    "board_cm": [200.0, 120.0],
    "images": [],                    # images imported in the viewer
}


def _merge(base, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load() -> dict:
    data = copy.deepcopy(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            _merge(data, json.load(f))
    except (OSError, ValueError):
        pass
    return data


def save(data: dict):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
