"""Presentation-remote input.

A USB presentation remote is seen by the operating system as a HID keyboard:
each button sends an ordinary key event. Most remotes send Page Down / Page Up
(some send Right / Left arrows, or B / F5 for the extra buttons).

The application receives the key events from the GUI toolkit and gives this
module three numbers per event:
    key   - toolkit key code (Qt::Key, e.g. 0x01000017 = Page Down)
    scan  - native scan code from the OS (hardware position of the key)
    vk    - native virtual-key code (Windows VK_*, X11 keysym ...)

The two buttons are mapped to actions:
    NEXT     -> left click at the current pointer position
    PREVIOUS -> right click at the current pointer position

The actual codes of the user's remote are recorded with the "Learn" function
(see the Remote tab of the settings) and every received event is logged so the
codes can be documented.

Without a remote (testing): the mouse can play the role of the remote: left
mouse button = Next, right mouse button = Previous, applied at the HAND
position, not at the mouse position (see interaction.py / main window).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum


class RemoteAction(str, Enum):
    NEXT = "next"            # -> left click
    PREVIOUS = "previous"    # -> right click

    @property
    def click(self) -> str:
        return "left" if self is RemoteAction.NEXT else "right"


# Qt key codes of the usual remote keys (kept as plain ints: no Qt import here)
QT_KEY_PAGE_UP = 0x01000016
QT_KEY_PAGE_DOWN = 0x01000017
QT_KEY_LEFT = 0x01000012
QT_KEY_RIGHT = 0x01000014


@dataclass
class KeyBinding:
    key: int                 # toolkit key code
    scan: int = 0            # native scan code (0 = unknown, match on key only)
    vk: int = 0
    name: str = ""

    def matches(self, key: int, scan: int, vk: int) -> bool:
        if self.scan and scan:
            return self.scan == scan and (not self.key or self.key == key)
        return self.key == key

    def to_dict(self):
        return {"key": self.key, "scan": self.scan, "vk": self.vk, "name": self.name}

    @classmethod
    def from_dict(cls, d):
        return cls(int(d.get("key", 0)), int(d.get("scan", 0)), int(d.get("vk", 0)), d.get("name", ""))


def default_bindings() -> dict[str, list[KeyBinding]]:
    return {
        RemoteAction.NEXT.value: [KeyBinding(QT_KEY_PAGE_DOWN, name="Page Down"),
                                  KeyBinding(QT_KEY_RIGHT, name="Right")],
        RemoteAction.PREVIOUS.value: [KeyBinding(QT_KEY_PAGE_UP, name="Page Up"),
                                      KeyBinding(QT_KEY_LEFT, name="Left")],
    }


@dataclass
class KeyEventRecord:
    t: float
    name: str
    key: int
    scan: int
    vk: int
    action: str | None


@dataclass
class RemoteInput:
    bindings: dict = field(default_factory=default_bindings)
    last_event_time: float | None = None      # last matched remote key
    log: list = field(default_factory=list)   # recent key events (for docs)

    def handle_key(self, key: int, scan: int, vk: int, name: str = "") -> RemoteAction | None:
        """Return the action bound to this key event, or None."""
        action = None
        for act, binds in self.bindings.items():
            if any(b.matches(key, scan, vk) for b in binds):
                action = RemoteAction(act)
                break
        self.log.append(KeyEventRecord(time.time(), name, key, scan, vk, action.value if action else None))
        del self.log[:-50]
        if action:
            self.last_event_time = time.time()
        return action

    def learn(self, action: RemoteAction, key: int, scan: int, vk: int, name: str):
        """Replace the bindings of ``action`` by the key just pressed."""
        other = RemoteAction.PREVIOUS if action is RemoteAction.NEXT else RemoteAction.NEXT
        new = KeyBinding(key, scan, vk, name)
        # a key cannot trigger both actions
        self.bindings[other.value] = [b for b in self.bindings[other.value]
                                      if not b.matches(key, scan, vk)]
        self.bindings[action.value] = [new]

    def to_dict(self):
        return {a: [b.to_dict() for b in bs] for a, bs in self.bindings.items()}

    def load_dict(self, d):
        if not d:
            return
        b = default_bindings()
        for a in b:
            if a in d and d[a]:
                b[a] = [KeyBinding.from_dict(x) for x in d[a]]
        self.bindings = b

    def describe(self, action: RemoteAction) -> str:
        return " / ".join(b.name or hex(b.key) for b in self.bindings.get(action.value, []))
