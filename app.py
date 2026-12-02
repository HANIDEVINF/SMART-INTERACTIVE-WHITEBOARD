"""app.py - Etat global et logique d'interaction : pile d'ecrans, pointeur, clics, messages.
Il contient aussi l'etat de la vision (image camera, position du marqueur, calibration) que
main.py met a jour a chaque image et que les ecrans camera affichent dans la meme fenetre."""
import time
from collections import deque
import numpy as np
import config as C
import assets
from ui import put_text, draw_pointer, draw_ring, fill_rounded, get_background
from screens import MainMenu
from pip import draw_pip


class App:
    def __init__(self):
        self.stack, self.requests, self.pointer = [], [], None
        self.images = assets.load_images()
        self.board_base = get_background(False).copy()   # fond uni en degrade pour le dessin
        self.board_layer = self.board_base.copy()        # dessin libre persistant
        self._toast, self._flash = ("", 0.0), None
        # ---- etat de la vision (rempli par main.py)
        self.cam_frame, self.cam_frame_id = None, -1
        self.cam_ok, self.cam_kind, self.cam_label, self.cam_key, self.cam_error = False, "pc", "No camera", "", ""
        self.cam_blank = False
        self.det_pos, self.mask = None, None
        self.mapper, self.detector = None, None
        self.show_pip, self.pip_corner = True, 0          # mini-ecran camera + masque (touche d / v)
        self.dwell_on, self._dwell, self.dwell_progress = True, None, 0.0
        # ---- gestes de la main : pince (zoom) et balayage (changer de page)
        self.pinch_ratio, self.pinching = None, False
        self._pinch_y, self._pinch_acc = None, 0.0
        self._trail, self._last_swipe = deque(), 0.0
        self.push(MainMenu(self))

    # ---- navigation
    @property
    def current(self):
        return self.stack[-1]

    def push(self, screen):
        self.stack.append(screen)

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop()

    def home(self):
        del self.stack[1:]

    def reset(self):
        self.home()
        self.board_layer[:] = self.board_base
        self.toast("Application reset")

    # ---- messages et requetes vers la boucle principale (changer de camera, quitter...)
    def toast(self, msg, secs=1.8):
        self._toast = (msg, time.time() + secs)

    def request(self, name, arg=None):
        self.requests.append((name, arg))

    def pop_requests(self):
        r, self.requests = self.requests, []
        return r

    # ---- boucle
    def update(self, pointer):
        self.pointer = pointer
        self._update_gestures(pointer)
        self.current.update(pointer)
        self._update_dwell(pointer)

    def _update_gestures(self, pointer):
        """Pince + main qui monte/descend = zoom (via on_wheel) ; balayage horizontal = on_swipe."""
        scr, now, r = self.current, time.time(), self.pinch_ratio
        if not scr.hand_zoom or pointer is None or r is None:
            self.pinching = False
        elif self.pinching:
            self.pinching = r < C.PINCH_OFF
        else:
            self.pinching = r < C.PINCH_ON
        if self.pinching:
            y = pointer[1]
            if self._pinch_y is None:
                self._pinch_y, self._pinch_acc = y, 0.0
            else:
                self._pinch_acc += self._pinch_y - y          # main vers le haut = positif
                self._pinch_y = y
                while self._pinch_acc >= C.PINCH_STEP:
                    scr.on_wheel(True)
                    self._pinch_acc -= C.PINCH_STEP
                while self._pinch_acc <= -C.PINCH_STEP:
                    scr.on_wheel(False)
                    self._pinch_acc += C.PINCH_STEP
        else:
            self._pinch_y = None
        if pointer is None or self.pinching or not scr.hand_swipe:
            self._trail.clear()
            return
        self._trail.append((now, pointer[0], pointer[1]))
        while self._trail and now - self._trail[0][0] > C.SWIPE_WINDOW:
            self._trail.popleft()
        if now - self._last_swipe < C.SWIPE_COOLDOWN:
            return
        _, x0, y0 = self._trail[0]
        dx, dy = pointer[0] - x0, pointer[1] - y0
        if abs(dx) >= C.SWIPE_DIST and abs(dy) <= 0.6 * abs(dx):
            self._last_swipe = now
            self._trail.clear()
            scr.on_swipe("left" if dx < 0 else "right")

    def _update_dwell(self, pointer):
        """Main immobile assez longtemps sur un bouton (ou sur le dessin) = clic gauche."""
        scr, now = self.current, time.time()
        self.dwell_progress = 0.0
        if not self.dwell_on or pointer is None or scr.wants_mouse or scr.hide_overlays or self.pinching:
            self._dwell = None
            return
        x, y = pointer
        d = self._dwell
        if d is None or (x - d["x"]) ** 2 + (y - d["y"]) ** 2 > C.DWELL_RADIUS ** 2:
            self._dwell = {"x": x, "y": y, "t": now, "fired": False}   # la main a bouge : on repart
            return
        if d["fired"]:                       # il faut bouger avant de pouvoir recliquer
            return
        if not (scr.dwell_background or any(b.contains(x, y) for b in scr.buttons)):
            d["t"] = now
            return
        p = (now - d["t"]) / C.DWELL_TIME
        self.dwell_progress = min(p, 1.0)
        if p >= 1.0:
            d["fired"], self.dwell_progress = True, 0.0
            self._flash = (x, y, now, "left")
            scr.click(x, y, "left")

    def handle_event(self, ev):
        """ev = 'left' (Next) ou 'right' (Previous) de la telecommande : clic a la position du pointeur."""
        if self.pointer is None:
            if ev == "right":                       # Previous = retour : pas besoin du pointeur
                self.current.on_right_click()
            else:
                self.toast("Pointer not detected")
            return
        x, y = self.pointer
        self._flash = (x, y, time.time(), ev)
        self.current.click(x, y, ev)

    def handle_mouse(self, x, y, ev):
        """Souris (toujours utilisable pour regler : calibration, couleur, boutons) : 'left', 'right',
        'wheel_up', 'wheel_down'."""
        scr = self.current
        if ev in ("wheel_up", "wheel_down"):
            scr.on_wheel(ev == "wheel_up")
            return
        self._flash = (x, y, time.time(), ev)
        if scr.wants_mouse and scr.on_mouse(x, y, ev):
            return
        scr.click(x, y, ev)

    def handle_key(self, key):
        return self.current.on_key(key)

    def render(self):
        canvas = get_background(True).copy()
        scr = self.current
        scr.render(canvas, self.pointer)
        if scr.hide_overlays:
            return canvas
        now = time.time()
        if self.show_pip:                       # visible sur tous les ecrans
            draw_pip(canvas, self)
        if self._flash and now - self._flash[2] < 0.3:   # anneau de retour visuel du clic
            x, y, t0, ev = self._flash
            r = 22 + int((now - t0) / 0.3 * 40)
            draw_ring(canvas, x, y, r, r - 5, C.CLICK_LEFT if ev == "left" else C.CLICK_RIGHT,
                      alpha=1.0 - (now - t0) / 0.3)
        if self.dwell_progress > 0 and self.pointer is not None:     # anneau qui se referme
            p, (px, py) = self.dwell_progress, self.pointer
            draw_ring(canvas, px, py, 42 - int(20 * p), 37 - int(20 * p), C.GOLD_LIGHT, alpha=0.4 + 0.6 * p)
        if self.pinching and self.pointer is not None:               # pince active : anneau + indication
            px, py = self.pointer
            draw_ring(canvas, px, py, 36, 30, C.CLICK_RIGHT, alpha=1.0)
            put_text(canvas, "ZOOM: move up / down", px + 48, py - 6, 0.7, C.CLICK_RIGHT, 2)
        if self.pointer is not None and scr.show_pointer:
            draw_pointer(canvas, self.pointer)
        if now < self._toast[1]:
            w = 40 + 17 * len(self._toast[0])                 # message sur fond arrondi
            fill_rounded(canvas, max((C.UI_W - w) // 2, 0), C.UI_H - 70, w, 46, 23, (20, 12, 8), 0.85)
            put_text(canvas, self._toast[0], C.UI_W // 2, C.UI_H - 47, 0.8, C.POINTER_COLOR, 2, center=True)
        return canvas