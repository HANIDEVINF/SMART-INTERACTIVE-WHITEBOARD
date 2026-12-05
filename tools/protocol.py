"""Test protocol: recommended scenarios (requirements sections 2, 4, 5, 6, 11).

Each scenario gives default metadata and a default ground-truth label; the
label can always be changed live while recording (keys) or afterwards with
tools/hand_label.py. ``python tools/hand_record.py --list`` prints this table.

label: (hands, gesture)   gesture "-" = hand present but gesture not evaluated
"""
from __future__ import annotations

SCENARIOS = {
    # --- detection: what is / is not a hand ----------------------------------
    "one_hand":        dict(label=(1, "-"), desc="One hand moving in front of the camera"),
    "two_hands":       dict(label=(2, "-"), desc="Two hands at the same time"),
    "face_only":       dict(label=(0, "-"), desc="Face only, no hand (turn the head, talk, move)"),
    "hand_and_face":   dict(label=(1, "-"), desc="One hand next to / in front of the face"),
    "objects":         dict(label=(0, "-"), desc="Phone / book / pen on a stand, no hand in view"),
    "objects_in_hand": dict(label=(1, "-"), desc="Hand holding a phone / pen / the remote"),
    "partial_hidden":  dict(label=(1, "-"), desc="Hand partly hidden (behind a book, by the border)"),
    "enter_exit":      dict(label=(0, "-"), desc="Hand enters and leaves the image: press 1 / 0 live"),
    # --- gestures ---------------------------------------------------------------
    "gesture_open":     dict(label=(1, "OPEN"), desc="Open hand, rotate it slowly (palm / back)"),
    "gesture_closed":   dict(label=(1, "CLOSED"), desc="Fist, rotate it slowly"),
    "gesture_partial":  dict(label=(1, "PARTIAL"), desc="2, 3, 4 fingers, thumb only..."),
    "gesture_pointing": dict(label=(1, "POINTING"), desc="Index pointing in several directions"),
    "gesture_sequence": dict(label=(1, "OPEN"), desc="Fast changes: press o / c / p / i at each change"),
    # --- distance (set --distance in cm) -------------------------------------------
    "distance":         dict(label=(1, "-"), desc="Hand at a fixed distance, open / fist / pointing"),
    # --- motion -----------------------------------------------------------------------
    "motion_static":    dict(label=(1, "OPEN"), motion="static", desc="Hand still for 10 s (jitter)"),
    "motion_slow":      dict(label=(1, "-"), motion="slow", desc="Slow movements"),
    "motion_fast":      dict(label=(1, "-"), motion="fast", desc="Fast movements"),
    "motion_lr":        dict(label=(1, "-"), motion="left-right", desc="Left / right"),
    "motion_ud":        dict(label=(1, "-"), motion="up-down", desc="Up / down"),
    "motion_diagonal":  dict(label=(1, "-"), motion="diagonal", desc="Diagonals"),
    "motion_circle":    dict(label=(1, "-"), motion="circular", desc="Circles"),
    # --- environment (set --light / --background) -----------------------------------
    "light":            dict(label=(1, "-"), desc="Same gestures under --light normal / low / strong"),
    "background":       dict(label=(1, "-"), desc="--background light / dark / skin-like / busy"),
    "glove":            dict(label=(1, "-"), desc="Hand with a glove"),
    "palm_back":        dict(label=(1, "-"), desc="Alternate palm and back of the hand"),
}

DISTANCES_CM = (15, 30, 50, 100, 200, 300)
LIGHTS = ("normal", "low", "strong")
BACKGROUNDS = ("light", "dark", "skin-like", "busy")


def describe() -> str:
    lines = [f"{'scenario':18s} {'label':14s} description"]
    for name, s in SCENARIOS.items():
        hands, gesture = s["label"]
        lines.append(f"{name:18s} {f'{hands} hand(s) {gesture}':14s} {s['desc']}")
    return "\n".join(lines)
