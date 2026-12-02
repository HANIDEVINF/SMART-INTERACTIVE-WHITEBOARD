"""screens_camera.py - Tout ce qui touche a la camera, DANS la meme fenetre que l'application :
  - apercu camera (petite vignette sur toutes les pages : touche d) et page Camera (grande vue)
  - choix de la source : camera du PC / camera externe USB / camera de telephone
  - calibration : manuelle (clic des 4 coins) ou automatique (l'ecran projete clignote)
  - choix de la couleur du marqueur
La souris reste utilisable partout pour regler ; la telecommande/pointeur aussi (boutons)."""
import time
import cv2
import numpy as np
import config as C
import camera as camlib
import calibration as CAL
from ui import Button, ICONS, fill_rounded, draw_rounded_border, put_text, resize_nearest, FONT_SUB
from screens_base import Screen, TOP, draw_header, pill, nav_buttons
from mapping import (BoardMapper, compute_homography, apply_homography, reprojection_error,
                     is_convex_quad, quad_area)
from detection import MarkerDetector, sample_marker_params, sample_skin_params, save_params, PRESETS

NAMES = ["TL", "TR", "BR", "BL"]
WARN = C.POINTER_COLOR


# ------------------------------------------------------------------ vue camera dessinee dans le canvas
def _quad_in_image(mapper):
    pts = np.array([mapper.to_image(p) for p in CAL.BOARD_CORNERS], float)
    return np.clip(np.nan_to_num(pts, nan=0.0, posinf=1e5, neginf=-1e5), -1e5, 1e5)


def draw_camera_panel(canvas, app, x, y, w, h, overlays=True, frame=None, border=True):
    """Dessine l'image camera dans le rectangle (x,y,w,h) du canvas. Retourne la geometrie
    (ox, oy, echelle, largeur_image, hauteur_image) pour convertir un clic en pixel camera."""
    live = frame is None                                   # vue en direct (pas une capture figee)
    frame = app.cam_frame if live else frame
    if border:
        fill_rounded(canvas, x - 8, y - 8, w + 16, h + 16, 12, (14, 6, 20), 0.85)
        draw_rounded_border(canvas, x - 8, y - 8, w + 16, h + 16, 12, C.GOLD, 2)
    if frame is None:
        put_text(canvas, "No camera image", x + w // 2, y + h // 2, 0.8, C.GRAY, 1, center=True)
        return None
    fh, fw = frame.shape[:2]
    s = min(w / fw, h / fh)
    dw, dh = max(1, int(fw * s)), max(1, int(fh * s))
    ox, oy = x + (w - dw) // 2, y + (h - dh) // 2
    view = cv2.resize(frame, (dw, dh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    if overlays:
        if live and app.mask is not None:                            # pixels detectes (main) en rouge
            m = cv2.resize(app.mask.astype(np.uint8), (dw, dh), interpolation=cv2.INTER_NEAREST) > 0
            view[m] = (0.45 * view[m] + 0.55 * np.array((0, 0, 255))).astype(np.uint8)
        if app.mapper is not None:                                   # le tableau vu par la camera
            q = (_quad_in_image(app.mapper) * s).astype(np.int32)
            cv2.polylines(view, [q], True, (0, 255, 255), 2)
        if app.det_pos is not None:                                  # le marqueur detecte
            cv2.drawMarker(view, (int(app.det_pos[0] * s), int(app.det_pos[1] * s)),
                           (0, 0, 255), cv2.MARKER_CROSS, 22, 2)
        if live and app.mask is not None:                            # vignette du masque (comme l'ancienne vue debug)
            tw, th = max(48, dw // 4), max(36, dh // 4)
            t = cv2.resize(app.mask.astype(np.uint8) * 255, (tw, th), interpolation=cv2.INTER_NEAREST)
            view[:th, :tw] = np.dstack([t, t, t])
            cv2.rectangle(view, (0, 0), (tw - 1, th - 1), (0, 255, 255), 1)
    canvas[oy:oy + dh, ox:ox + dw] = view
    return (ox, oy, s, fw, fh)


def panel_hit(geom, x, y):
    """Clic (x,y) dans le canvas -> pixel de l'image camera, ou None s'il est hors de l'image."""
    if geom is None:
        return None
    ox, oy, s, fw, fh = geom
    fx, fy = (x - ox) / s, (y - oy) / s
    return (fx, fy) if 0 <= fx < fw and 0 <= fy < fh else None


def draw_pip(canvas, app):
    """Petit apercu camera en haut a droite de n'importe quelle page (touche d pour le masquer)."""
    w, h = 224, 168
    x, y = C.UI_W - w - 22, TOP + 18
    draw_camera_panel(canvas, app, x, y, w, h)
    put_text(canvas, "camera preview  (d = hide)", x, y + h + 24, 0.45, C.GRAY, 1, font=FONT_SUB)


# ------------------------------------------------------------------ page Camera (grande vue + choix de la source)
class CameraScreen(Screen):
    allow_pip = False
    PANEL = (50, 125, 640, 480)

    def __init__(self, app):
        super().__init__(app)
        self.geom = None
        x, w = 740, 500
        specs = [("pc", "PC camera", "Built-in webcam"),
                 ("usb", "USB camera", "External / phone as USB webcam"),
                 ("phone", "Phone camera", "Wi-Fi stream (IP Webcam, DroidCam)")]
        self.buttons = nav_buttons(app)
        self.src = {}
        for i, (k, lbl, sub) in enumerate(specs):
            b = Button(lbl, x, 118 + i * 88, w, 80, lambda k=k: self.pick(k), icon=ICONS["camera"], scale=0.9, sub=sub)
            self.src[k] = b
            self.buttons.append(b)
        self.pip_btn = Button("", x, 392, w, 60, self.toggle_pip, icon=ICONS["image"], scale=0.75)
        self.buttons += [self.pip_btn,
                         Button("Calibration", x, 462, w, 60, lambda: app.push(CalibChoiceScreen(app)),
                                icon=ICONS["fit"], scale=0.8),
                         Button("Marker color", x, 532, w, 60, lambda: app.push(MarkerPickScreen(app)),
                                icon=ICONS["target"], scale=0.8)]

    def pick(self, kind):
        if kind == "phone":
            self.app.push(PhoneScreen(self.app))
        else:
            self.app.request("camera", {"kind": kind})

    def toggle_pip(self):
        self.app.show_pip = not self.app.show_pip

    def update(self, pointer):
        for k, b in self.src.items():
            b.selected = self.app.cam_ok and self.app.cam_kind == k
        self.pip_btn.label = "Preview on every page: " + ("ON" if self.app.show_pip else "OFF")

    def render(self, canvas, pointer):
        app = self.app
        draw_header(canvas, "Camera")
        self.geom = draw_camera_panel(canvas, app, *self.PANEL)
        self.draw_buttons(canvas, pointer)
        if app.cam_ok:
            f = app.cam_frame
            size = f"  -  {f.shape[1]}x{f.shape[0]}" if f is not None else ""
            l1 = (f"{app.cam_label}{size}", C.TEXT)
        else:
            l1 = (f"No camera: {app.cam_error or 'not opened'} (mouse = pointer)", WARN)
        if app.cam_blank:
            l1 = ("Image looks blank/grey: camera covered, shutter closed or used by another app?", WARN)
        m = app.mapper
        l2 = (f"Calibrated ({getattr(m, 'mode', 'manual')})", C.TEXT) if m is not None else \
             ("Not calibrated: Settings > Calibration", WARN)
        l3 = (f"Marker detected at ({app.det_pos[0]:.0f}, {app.det_pos[1]:.0f})", C.TEXT) if app.det_pos is not None else \
             ("Marker not detected: Marker color", WARN)
        for k, (txt, col) in enumerate((l1, l2, l3)):
            put_text(canvas, txt, 50, 640 + k * 28, 0.6, col, 1, font=FONT_SUB, vmid=True)


# ------------------------------------------------------------------ camera du telephone : adresse IP
class PhoneScreen(Screen):
    captures_keys = True
    allow_pip = False

    def __init__(self, app):
        super().__init__(app)
        s = camlib.load_settings()
        self.text = s.get("url", "").replace("http://", "").replace("/video", "")
        self.buttons = nav_buttons(app)
        rows = [["1", "2", "3", "Del"], ["4", "5", "6", "."], ["7", "8", "9", ":"], ["0", "/", "Clear", "Connect"]]
        bw, bh, gap = 120, 70, 14
        x0, y0 = (C.UI_W - (4 * bw + 3 * gap)) // 2, 330
        for r, row in enumerate(rows):
            for c, lab in enumerate(row):
                act = {"Del": self.backspace, "Clear": self.clear, "Connect": self.connect}.get(lab) \
                    or (lambda ch=lab: self.type(ch))
                col = C.DANGER if lab in ("Del", "Clear") else (C.CARD_COLORS[2] if lab == "Connect" else None)
                self.buttons.append(Button(lab, x0 + c * (bw + gap), y0 + r * (bh + gap), bw, bh, act, color=col,
                                           scale=0.9 if len(lab) < 3 else 0.7, radius=12))

    def type(self, ch):
        if len(self.text) < 60:
            self.text += ch

    def backspace(self):
        self.text = self.text[:-1]

    def clear(self):
        self.text = ""

    def connect(self):
        url = camlib.normalize_url(self.text)
        if not url:
            self.app.toast("Type the phone address first (e.g. 192.168.1.20:8080)")
            return
        self.app.request("camera", {"kind": "phone", "url": url})
        self.app.pop()

    def on_key(self, key):
        if 48 <= key <= 57 or key in (46, 58, 47):
            self.type(chr(key))
        elif key == 8:
            self.backspace()
        elif key in (13, 10):
            self.connect()
        elif key == 27:
            self.app.pop()
        else:
            return False
        return True

    def render(self, canvas, pointer):
        draw_header(canvas, "Phone camera")
        lines = ["1) Install 'IP Webcam' (Android) or 'DroidCam' on the phone and start its server.",
                 "2) Phone and PC must be on the same Wi-Fi.",
                 "3) Type the address shown on the phone, e.g. 192.168.1.20:8080, then Connect.",
                 "Phone seen as a USB webcam (DroidCam USB, Phone Link)? Use 'USB camera' instead."]
        for k, t in enumerate(lines):
            put_text(canvas, t, 80, 124 + k * 28, 0.55, C.TEXT, 1, font=FONT_SUB, vmid=True)
        fill_rounded(canvas, 240, 250, 800, 64, 12, (14, 6, 20), 0.85)
        draw_rounded_border(canvas, 240, 250, 800, 64, 12, C.GOLD, 2)
        cursor = "_" if int(time.time() * 2) % 2 == 0 else " "
        put_text(canvas, "http://" + self.text + cursor, 262, 282, 0.95, C.GOLD_LIGHT, 2, vmid=True)
        self.draw_buttons(canvas, pointer)


# ------------------------------------------------------------------ calibration : choix manuel / automatique
class CalibChoiceScreen(Screen):
    allow_pip = False

    def __init__(self, app):
        super().__init__(app)
        self.buttons = nav_buttons(app) + [
            Button("Manual", 90, 190, 520, 170, lambda: app.push(ManualCalibScreen(app)),
                   color=C.CARD_COLORS[0], icon=ICONS["target"], scale=1.4, sub="Click the 4 corners", radius=16),
            Button("Automatic", 670, 190, 520, 170, lambda: app.push(AutoCalibScreen(app)),
                   color=C.CARD_COLORS[2], icon=ICONS["camera"], scale=1.4, sub="Detects the screen", radius=16)]

    def render(self, canvas, pointer):
        draw_header(canvas, "Calibration")
        self.draw_buttons(canvas, pointer)
        info = [(110, 392, "Works with any camera, even with no"), (110, 420, "projector: click the 4 corners of a"),
                (110, 448, "sheet of paper held before the camera."),
                (690, 392, "Needs the projected screen visible to"), (690, 420, "the camera. The screen flashes black,"),
                (690, 448, "then white (about 3 seconds).")]
        for x, y, t in info:
            put_text(canvas, t, x, y, 0.6, C.TEXT, 1, font=FONT_SUB)
        m = self.app.mapper
        txt = f"Current calibration: {getattr(m, 'mode', 'manual')}" if m is not None else "Not calibrated yet"
        put_text(canvas, txt, C.UI_W // 2, 540, 0.8, C.GOLD_LIGHT if m is not None else WARN, 1, center=True, font=FONT_SUB)


def _frame_area(app):
    f = app.cam_frame
    return float(f.shape[0] * f.shape[1]) if f is not None else float(C.CAM_W * C.CAM_H)


def _finish_calibration(app, corners, H, mode):
    CAL.save_calibration(corners, H, app.cam_key, mode, _frame_area(app))
    m = BoardMapper(H)
    m.mode = mode
    app.mapper = m
    app.toast(f"Calibration saved ({mode})")
    app.pop()
    app.pop()                                  # retour a la page precedente le choix manuel / automatique


# ------------------------------------------------------------------ calibration manuelle
class ManualCalibScreen(Screen):
    """Les 4 croix sont projetees aux coins ; on clique leurs 4 images dans la vue camera (HG, HD, BD, BG).
    Clics suivants = points de controle (cercles blancs au milieu des bords) : l'erreur est mesuree.
    Sans projecteur : cliquer les 4 coins d'une feuille tenue devant la camera. Clic droit = annuler."""
    wants_mouse = captures_keys = True
    show_pointer = False
    allow_pip = False
    PANEL = (320, 112, 640, 470)

    def __init__(self, app):
        super().__init__(app)
        self.pts, self.checks, self.H, self.geom, self.msg = [], [], None, None, ""
        self.buttons = [Button("Cancel", 330, 616, 150, 60, app.pop, color=C.DANGER, scale=0.7),
                        Button("Reset", 500, 616, 120, 60, self.reset, scale=0.7),
                        Button("Save", 660, 616, 160, 60, self.save, color=C.CARD_COLORS[2], scale=0.8)]
        self._recompute()

    def reset(self):
        self.pts, self.checks = [], []
        self._recompute()

    def _recompute(self):
        self.H = None
        n = len(self.pts)
        if n < 4:
            self.msg = f"Click corner {NAMES[n]} ({n}/4)   -   right click = undo"
            return
        if not is_convex_quad(self.pts):
            self.msg = "Bad order / not convex: press r"
        elif quad_area(self.pts) / _frame_area(self.app) < C.MIN_QUAD_FRAC:
            self.msg = "Board too small in the image: wrong clicks or camera too far. Press r"
        else:
            self.H = compute_homography(self.pts, CAL.PATTERN_PTS)
            self.msg = f"4-corner fit {reprojection_error(self.H, self.pts, CAL.PATTERN_PTS):.2f}px"
            if self.checks:
                errs = [np.min(np.hypot(*(CAL.CHECK_PTS - apply_homography(self.H, c)[0]).T)) for c in self.checks]
                self.msg += f" | check error: {np.mean(errs):.1f} board px"
            self.msg += "   |   ENTER = save"

    def save(self):
        if self.H is None:
            self.app.toast("Click the 4 corners first")
            return
        _finish_calibration(self.app, self.pts, self.H, "manual")

    def on_mouse(self, x, y, ev):
        hit = panel_hit(self.geom, x, y)
        if hit is None:
            return False
        if ev == "left":
            (self.pts if len(self.pts) < 4 else self.checks).append(hit)
        elif ev == "right":
            (self.checks or self.pts or [None]).pop()
        else:
            return False
        self._recompute()
        return True

    def on_key(self, key):
        if key in (13, 10):
            self.save()
        elif key == ord('r'):
            self.reset()
        elif key == 8 and (self.checks or self.pts):
            (self.checks or self.pts).pop()
            self._recompute()
        elif key == 27:
            self.app.pop()
        else:
            return False
        return True

    def render(self, canvas, pointer):
        canvas[:] = (30, 30, 30)
        for (x, y), n, dx in zip(CAL.PATTERN_PTS, NAMES, (42, -82, -82, 42)):       # les 4 croix projetees
            cv2.drawMarker(canvas, (int(x), int(y)), (0, 140, 255), cv2.MARKER_CROSS, 60, 4)
            put_text(canvas, n, x + dx, y + 8, 0.7, (0, 140, 255), 2)
        for x, y in CAL.CHECK_PTS:                                                  # points de controle
            cv2.circle(canvas, (int(x), int(y)), 9, (255, 255, 255), -1)
        put_text(canvas, "Click the 4 corners of the board in the camera image: TL, TR, BR, BL",
                 C.UI_W // 2, 75, 0.7, C.TEXT, 1, center=True)
        put_text(canvas, "No projector? Click the 4 corners of a sheet of paper held in front of the camera.",
                 C.UI_W // 2, 100, 0.55, C.GRAY, 1, center=True, font=FONT_SUB)
        self.geom = draw_camera_panel(canvas, self.app, *self.PANEL, overlays=False)
        if self.geom:
            ox, oy, s = self.geom[:3]
            to_c = lambda p: (int(ox + p[0] * s), int(oy + p[1] * s))
            if self.H is not None:                                                    # points predits
                Hinv = np.linalg.inv(self.H)
                for g in np.vstack([CAL.PATTERN_PTS, CAL.CHECK_PTS]):
                    cv2.circle(canvas, to_c(apply_homography(Hinv, g)[0]), 7, (0, 0, 255), 1)
            for i, p in enumerate(self.pts):
                cv2.circle(canvas, to_c(p), 5, (0, 255, 255), -1)
                put_text(canvas, NAMES[i], to_c(p)[0] + 8, to_c(p)[1] - 8, 0.6, (0, 255, 255), 2)
            for p in self.checks:
                cv2.circle(canvas, to_c(p), 4, (255, 0, 255), -1)
        put_text(canvas, self.msg, C.UI_W // 2, 600, 0.65, C.GOLD_LIGHT, 1, center=True, font=FONT_SUB)
        self.draw_buttons(canvas, pointer)


# ------------------------------------------------------------------ calibration automatique
class AutoCalibScreen(Screen):
    """L'ecran projete devient noir (1 s + 0,6 s de mesure) puis blanc (idem). La difference des deux images
    camera = la zone projetee ; ses 4 coins donnent l'homographie (calibration.detect_board_corners)."""
    captures_keys = True
    allow_pip = False
    PANEL = (40, 125, 640, 480)

    def __init__(self, app):
        super().__init__(app)
        self.phase, self.t0, self.msg, self.ok = "intro", 0.0, "", False
        self.corners, self.snap, self.geom = None, None, None
        self.acc, self.n, self._last_id = {}, {}, -1
        self._set_buttons()

    @property
    def hide_overlays(self):
        return self.phase in ("dark", "bright")

    @property
    def show_pointer(self):
        return self.phase in ("intro", "result")

    def _set_buttons(self):
        a, x = self.app, 740
        self.buttons = nav_buttons(a)
        if self.phase == "intro":
            self.buttons.append(Button("Start", x, 380, 500, 80, self.start, color=C.CARD_COLORS[2],
                                       icon=ICONS["camera"], scale=1.0))
        elif self.phase == "result":
            if self.ok:
                self.buttons.append(Button("Save", x, 330, 500, 80, self.save, color=C.CARD_COLORS[2],
                                           icon=ICONS["fit"], scale=1.0))
            self.buttons.append(Button("Retry", x, 430, 500, 70, self.retry, icon=ICONS["camera"], scale=0.9))
        if self.phase in ("intro", "result"):
            self.buttons.append(Button("Manual instead", x, 520, 500, 70, self.manual, icon=ICONS["target"], scale=0.9))

    def click(self, x, y, button):
        if self.phase in ("dark", "bright"):
            return                                 # pendant le clignotement : rien
        super().click(x, y, button)

    def start(self):
        self.phase, self.t0 = "dark", time.time()
        self.acc, self.n, self._last_id = {}, {}, -1
        self._set_buttons()

    def retry(self):
        self.phase, self.ok, self.msg = "intro", False, ""
        self._set_buttons()

    def manual(self):
        self.app.pop()
        self.app.push(ManualCalibScreen(self.app))

    def save(self):
        if self.ok:
            H = compute_homography(self.corners, CAL.BOARD_CORNERS)
            _finish_calibration(self.app, self.corners, H, "auto")

    def on_key(self, key):
        if key in (13, 10):
            self.start() if self.phase == "intro" else (self.save() if self.phase == "result" else None)
        elif key == ord('r') and self.phase == "result":
            self.retry()
        elif key == 27:
            self.app.pop()
        else:
            return False
        return True

    def update(self, pointer):
        if self.phase not in ("dark", "bright"):
            return
        app, now = self.app, time.time()
        dt = now - self.t0
        if C.AUTO_SETTLE <= dt < C.AUTO_SETTLE + C.AUTO_CAPTURE and app.cam_frame is not None \
                and app.cam_frame_id != self._last_id:                 # moyenne des images (moins de bruit)
            self._last_id = app.cam_frame_id
            f = app.cam_frame.astype(np.float32)
            self.acc[self.phase] = self.acc.get(self.phase, 0) + f
            self.n[self.phase] = self.n.get(self.phase, 0) + 1
        if dt >= C.AUTO_SETTLE + C.AUTO_CAPTURE:
            if self.phase == "dark":
                self.phase, self.t0, self._last_id = "bright", now, -1
            else:
                self.finish()

    def finish(self):
        self.phase = "result"
        if self.n.get("dark", 0) < 2 or self.n.get("bright", 0) < 2:
            self.ok, self.msg = False, "The camera gave no images. Check the camera (Camera page)."
            self._set_buttons()
            return
        dark = (self.acc["dark"] / self.n["dark"]).astype(np.uint8)
        bright = (self.acc["bright"] / self.n["bright"]).astype(np.uint8)
        self.snap = bright
        corners, err = CAL.detect_board_corners(dark, bright)
        if corners is None:
            self.ok, self.msg = False, err
        elif not CAL.calibration_is_valid(corners, bright.shape[0] * bright.shape[1]):
            self.ok, self.msg = False, "Detected area is too small or distorted: bring the camera closer / re-aim it"
        else:
            self.ok, self.corners = True, corners
            self.msg = "Screen detected. Check the green outline, then Save."
        self._set_buttons()

    def render(self, canvas, pointer):
        if self.phase == "dark":
            canvas[:] = 0
            return
        if self.phase == "bright":
            canvas[:] = 255
            return
        draw_header(canvas, "Automatic calibration")
        frame = self.snap if self.phase == "result" else None
        self.geom = draw_camera_panel(canvas, self.app, *self.PANEL, overlays=False, frame=frame)
        if self.phase == "result" and self.ok and self.geom:
            ox, oy, s = self.geom[:3]
            q = np.array([[ox + p[0] * s, oy + p[1] * s] for p in self.corners], np.int32)
            cv2.polylines(canvas, [q], True, (0, 255, 0), 3)
            for i, p in enumerate(q):
                put_text(canvas, NAMES[i], p[0] + 8, p[1] - 8, 0.6, (0, 255, 0), 2)
        if self.phase == "intro":
            lines = ["The projected screen must be visible",
                     "in the camera image (left).",
                     "Start: the screen flashes black, then",
                     "white (about 3 seconds).",
                     "Do not move the camera or the board."]
            for k, t in enumerate(lines):
                put_text(canvas, t, 740, 140 + k * 36, 0.62, C.TEXT, 1, font=FONT_SUB)
        else:
            col = (80, 220, 80) if self.ok else WARN
            words, line, y = self.msg.split(), "", 150
            for w in words:                          # retour a la ligne simple
                if len(line) + len(w) > 40:
                    put_text(canvas, line, 740, y, 0.62, col, 1, font=FONT_SUB)
                    line, y = "", y + 34
                line = (line + " " + w).strip()
            put_text(canvas, line, 740, y, 0.62, col, 1, font=FONT_SUB)
        self.draw_buttons(canvas, pointer)


# ------------------------------------------------------------------ couleur de la main / du marqueur
class MarkerPickScreen(Screen):
    """Cliquer (souris) sur la MAIN (ou l'objet) dans l'image camera : sa couleur est memorisee.
    Les pixels retenus s'affichent en rouge. Deux modes : HAND (peau, YCrCb) ou COLOR (marqueur, HSV)."""
    wants_mouse = captures_keys = True
    show_pointer = False
    allow_pip = False
    PANEL = (50, 125, 640, 480)

    def __init__(self, app):
        super().__init__(app)
        self.params, self.geom, self.learn_hand = None, None, True
        self.mode_btn = Button("", 740, 125, 500, 70, self.toggle_mode, icon=ICONS["target"], scale=0.8)
        self.buttons = nav_buttons(app) + [
            self.mode_btn,
            Button("Green marker", 740, 205, 240, 70, lambda: self.preset("green"), color=C.CARD_COLORS[2], scale=0.7),
            Button("Blue marker", 1000, 205, 240, 70, lambda: self.preset("blue"), color=C.CARD_COLORS[3], scale=0.7),
            Button("Save", 740, 520, 240, 70, self.save, color=C.CARD_COLORS[2], scale=0.9),
            Button("Cancel", 1000, 520, 240, 70, app.pop, color=C.DANGER, scale=0.9)]
        self.update(None)

    def toggle_mode(self):
        self.learn_hand = not self.learn_hand

    def update(self, pointer):
        self.mode_btn.label = "Learn: HAND (skin colour)" if self.learn_hand else "Learn: COLOR (marker object)"

    def preset(self, name):
        self.params = dict(PRESETS[name])
        self.learn_hand = False

    def save(self):
        if self.params is None:
            self.app.toast("Click on your hand in the camera image first")
            return
        if self.app.detector is not None:
            self.app.detector.set_params(self.params)
        save_params(self.params)
        self.app.toast("Hand / marker colour saved")
        self.app.pop()

    def on_mouse(self, x, y, ev):
        hit = panel_hit(self.geom, x, y)
        if hit is None or ev != "left" or self.app.cam_frame is None:
            return False
        sample = sample_skin_params if self.learn_hand else sample_marker_params
        p = sample(self.app.cam_frame, *hit)
        if p is not None:
            self.params = p
        return True

    def on_key(self, key):
        if key in (13, 10):
            self.save()
        elif key == 27:
            self.app.pop()
        else:
            return False
        return True

    def render(self, canvas, pointer):
        app = self.app
        draw_header(canvas, "Hand / marker colour")
        p = self.params or (app.detector.params if app.detector is not None else None)
        frame = app.cam_frame
        if p is not None and frame is not None:                       # apercu : pixels retenus en rouge
            mask = MarkerDetector(p).segment(frame)
            ys, xs = np.nonzero(mask)
            frame = frame.copy()
            frame[ys * C.DETECT_STRIDE, xs * C.DETECT_STRIDE] = (0, 0, 255)
        self.geom = draw_camera_panel(canvas, app, *self.PANEL, overlays=False, frame=frame)
        what = "your HAND" if self.learn_hand else "your object"
        for k, t in enumerate([f"Click on {what} in the camera",
                               "image (under the projected light).",
                               "Only it must turn red. Then Save."]):
            put_text(canvas, t, 740, 320 + k * 32, 0.62, C.TEXT, 1, font=FONT_SUB)
        if p is not None:
            if p.get("mode") == "hand":
                put_text(canvas, f"HAND  Cr {p['cr_min']:.0f}-{p['cr_max']:.0f}  Cb {p['cb_min']:.0f}-{p['cb_max']:.0f}",
                         740, 440, 0.65, C.GOLD_LIGHT, 1, font=FONT_SUB)
            else:
                put_text(canvas, f"H={p['hue']:.0f}  S>={p['s_min']:.2f}  V>={p['v_min']:.2f}", 740, 440, 0.65,
                         C.GOLD_LIGHT, 1, font=FONT_SUB)
                if not (75 <= p["hue"] <= 255):
                    put_text(canvas, "Red/orange/pink = UI colours and skin: prefer green or blue",
                             740, 475, 0.5, WARN, 1, font=FONT_SUB)
        self.draw_buttons(canvas, pointer)