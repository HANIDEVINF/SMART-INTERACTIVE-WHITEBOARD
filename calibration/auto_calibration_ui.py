"""Pygame screen for the automatic projector-camera calibration.

Three phases:

    intro    live camera preview + instructions + [Start]
    running  full-window black image showing ONE white dot at a time
             (no header, status bar or pointer: anything else that is
              bright would be mistaken for a dot).  Right click / Esc
              aborts.
    result   camera preview with the detected dots, the board outline,
             the reprojection error, and [Save & use] / [Retry].

The measurement logic lives in :mod:`calibration.auto_calibration`; this
file only draws and forwards camera frames.
"""

from __future__ import annotations

import logging
import time

import pygame

from calibration.auto_calibration import (AutoCalibrator,
                                          screen_corners_in_camera)
from calibration.calibration_ui import _CameraPanelScreen
from interface.components import (Button, COLORS, FONT_M, FONT_MB, FONT_S,
                                  fit_surface, layout_row)

logger = logging.getLogger(__name__)

QUALITY_COLOR = {"excellent": "success", "good": "success", "poor": "warn",
                 "failed": "danger"}
NO_FRAME_TIMEOUT = 6.0      # s without a new camera frame -> abort


class AutoCalibrationScreen(_CameraPanelScreen):
    title = "Auto calibration"
    subtitle = "The projector shows dots, the camera finds them"

    def __init__(self, app):
        super().__init__(app)
        self.phase = "intro"
        self.calibrator = AutoCalibrator(
            app.width, app.height,
            settle=float(app.settings.get("auto_cal_settle", 0.9)))
        self._failure = ""
        self._last_frame_time = 0.0
        self._last_seen_id = -1

        rects = layout_row(self.toolbar_row_rect(), [170, 190, 190], gap=18,
                           align="right")
        self.btn_retry = Button(*rects[0], "Retry", on_click=self._start,
                                style="secondary", font=FONT_S)
        self.btn_start = Button(*rects[1], "Start", on_click=self._start,
                                style="success", font=FONT_S)
        self.btn_save = Button(*rects[2], "Save & use", on_click=self._save,
                               style="success", font=FONT_S)
        self.buttons = [self.btn_retry, self.btn_start, self.btn_save]
        self._sync_buttons()

    # -- phase helpers -----------------------------------------------------

    @property
    def hide_overlays(self) -> bool:
        """The app skips its status bar / pointer while the dots run."""
        return self.phase == "running"

    def _sync_buttons(self):
        self.btn_start.visible = self.phase == "intro"
        self.btn_retry.visible = self.phase == "result"
        self.btn_save.visible = (self.phase == "result" and
                                 self.calibrator.result is not None and
                                 self.calibrator.result.ok)

    def on_enter(self):
        self.calibrator.abort()
        self.calibrator.settle = float(
            self.app.settings.get("auto_cal_settle", 0.9))
        self.phase, self._failure = "intro", ""
        self._sync_buttons()

    def _start(self):
        if not self.app.camera_ok:
            self.flash("No camera available")
            return
        now = time.time()
        self._failure = ""
        self._last_frame_time, self._last_seen_id = now, -1
        self.calibrator.start(now)
        self.phase = "running"
        self._sync_buttons()
        logger.info("Automatic calibration started (%d dots)",
                    len(self.calibrator.targets))

    def _finish(self):
        res = self.calibrator.result
        self.phase = "result"
        if res is not None and res.ok:
            corners = screen_corners_in_camera(res.H, self.app.width,
                                               self.app.height)
            self.app.calibration.apply_homography(res.H, corners)
            self.app.tracker.reset()
            logger.info("Auto calibration: rms=%.2f px max=%.2f px (%s)",
                        res.rms, res.max_error, res.quality)
        else:
            self._failure = res.message if res else "calibration aborted"
        self._sync_buttons()

    def _save(self):
        if self.app.calibration.save():
            self.flash("Calibration saved")
        else:
            self.flash("Could not save calibration")

    # -- interaction -------------------------------------------------------

    def on_click(self, pos, button):
        if self.phase == "running":
            if button == "right":                   # abort
                self.calibrator.abort()
                self.phase = "intro"
                self._sync_buttons()
            return True                              # ignore left clicks
        return super().on_click(pos, button)

    def on_right_click(self, pos):
        self.app.go_back()
        return True

    # -- per frame ---------------------------------------------------------

    def update(self, dt):
        super().update(dt)
        self.btn_start.enabled = self.app.camera_ok
        if self.phase != "running":
            return
        frame, fid = self.app.camera.read_latest()
        now = time.time()
        if fid != self._last_seen_id:
            self._last_seen_id, self._last_frame_time = fid, now
        elif now - self._last_frame_time > NO_FRAME_TIMEOUT:
            self.calibrator.abort()
            self.phase = "result"
            self._failure = "no new camera frames - is the camera working?"
            self._sync_buttons()
            return
        self.calibrator.update(frame, fid, now)
        if self.calibrator.state == AutoCalibrator.DONE:
            self._finish()

    # -- rendering ---------------------------------------------------------

    def draw(self):
        if self.phase != "running":
            super().draw()
            return
        s = self.app.screen
        s.fill((0, 0, 0))
        dot = self.calibrator.current_dot
        if dot is not None:
            r = max(14, self.h // 34)
            pygame.draw.circle(s, (255, 255, 255), (int(dot[0]), int(dot[1])), r)

    def draw_body(self, s):
        # Info strip.
        pygame.draw.rect(s, COLORS["panel"], self.strip, border_radius=10)
        res = self.calibrator.result
        if self.phase == "intro":
            msg, color = ("Camera must see the whole projection. Dim the room "
                          "lights, keep hands out of view, press Start.",
                          COLORS["text"])
        elif res is not None and res.ok:
            msg = (f"{res.quality.upper()}  -  RMS error {res.rms:.1f} px, "
                   f"worst {res.max_error:.1f} px, "
                   f"{len(res.cam_points)}/{len(self.calibrator.targets)} dots"
                   f"{', ' + str(res.dropped) + ' outlier dropped' if res.dropped else ''}")
            color = COLORS[QUALITY_COLOR[res.quality]]
        else:
            msg, color = f"Failed: {self._failure}", COLORS["danger"]
        t = fit_surface(FONT_S.render(msg, True, color), self.strip.w - 24)
        s.blit(t, t.get_rect(midleft=(self.strip.x + 12, self.strip.centery)))

        self._draw_camera_panel(s)
        if self.phase != "result" or res is None or not res.ok:
            return

        # Board outline (where the camera sees the projected image).
        corners = screen_corners_in_camera(res.H, self.app.width,
                                           self.app.height)
        if corners is not None and self._cam_surf is not None:
            pts = [self._camera_to_panel(x, y) for x, y in corners]
            pygame.draw.lines(s, COLORS["accent"], True,
                              [(int(a), int(b)) for a, b in pts], 3)
        # Detected dots with their individual errors.
        for i, ((x, y), e) in enumerate(zip(res.cam_points, res.errors)):
            px, py = self._camera_to_panel(x, y)
            col = COLORS["success"] if e < 6 else COLORS["warn"]
            pygame.draw.circle(s, (10, 12, 20), (int(px), int(py)), 11)
            pygame.draw.circle(s, col, (int(px), int(py)), 9, 3)
            lab = FONT_S.render(f"{e:.1f}", True, COLORS["text"])
            s.blit(lab, (int(px) + 12, int(py) - 10))
        if res.quality == "poor":
            hint = FONT_M.render("Poor fit: reduce glare, steady the camera "
                                 "and retry.", True, COLORS["warn"])
            s.blit(hint, hint.get_rect(midbottom=(self.panel.centerx,
                                                  self.panel.bottom - 10)))
