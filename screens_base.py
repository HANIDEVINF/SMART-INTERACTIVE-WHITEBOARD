"""screens_base.py - Classe de base des ecrans + elements communs (entete, pastille, boutons de nav)."""
import config as C
import ui
from ui import Button, ICONS, fill_gradient, fill_rect, fill_rounded_grad, draw_rounded_border, put_text, diamond, shade

TOP = 90  # hauteur de la barre superieure


def draw_header(canvas, title):
    fill_gradient(canvas, 0, 0, C.UI_W, TOP, C.HEADER_TOP, C.HEADER_BOTTOM)   # velours
    fill_rect(canvas, 0, TOP - 7, C.UI_W, 3, C.GOLD)                          # double filet dore
    fill_rect(canvas, 0, TOP - 2, C.UI_W, 1, C.GOLD_DARK)
    if title:
        diamond(canvas, 252, TOP // 2 - 3, 7, C.GOLD_LIGHT)
        put_text(canvas, title, 275, TOP // 2 - 3, 1.1, C.GOLD_LIGHT, 2, shadow=True, vmid=True)


def pill(canvas, x, y, w, h, color, text, text_color=C.BG_BOTTOM, scale=0.7):
    fill_rounded_grad(canvas, x, y, w, h, h // 2, shade(color, 1.2), shade(color, 0.8))
    draw_rounded_border(canvas, x, y, w, h, h // 2, C.GOLD_DARK, 2)
    put_text(canvas, text, x + w // 2, y + h // 2, scale, text_color, 2, center=True)


def nav_buttons(app):
    return [Button("Home", 10, 10, 110, 70, app.home, icon=ICONS["home"], radius=14),
            Button("Back", 130, 10, 110, 70, app.pop, icon=ICONS["back"], radius=14)]


class Screen:
    """Chaque ecran a : render(canvas, pointer), update(pointer), click(x, y, 'left'|'right').
    Clic gauche (Next) = selection ; clic droit (Previous) = retour (ou action speciale)."""
    wants_mouse = False      # l'ecran traite lui-meme les clics souris (ex. cliquer dans l'image camera)
    captures_keys = False    # pas de raccourcis globaux (q, c, m, d) pendant la saisie
    hide_overlays = False    # pas de pointeur / message / apercu camera par-dessus
    show_pointer = True
    allow_pip = True         # l'apercu camera (touche d) peut s'afficher par-dessus
    dwell_background = False  # le maintien sur le fond (pas sur un bouton) declenche aussi un clic
    hand_zoom = False        # pince (pouce+index) puis main haut/bas = zoom + / - (utilise on_wheel)
    hand_swipe = False       # balayage horizontal de la main = on_swipe('left' | 'right')

    def __init__(self, app):
        self.app = app
        self.buttons = []

    def update(self, pointer):
        pass

    def draw_buttons(self, canvas, pointer):
        for b in self.buttons:
            b.draw(canvas, pointer)

    def click(self, x, y, button):
        if button == "left":
            for b in self.buttons:
                if b.contains(x, y):
                    b.action()
                    return
            self.on_background_click(x, y)
        else:
            self.on_right_click()

    def on_background_click(self, x, y):
        pass

    def on_right_click(self):
        self.app.pop()

    # ---- entrees directes (souris / clavier / molette)
    def on_mouse(self, x, y, ev):
        return False

    def on_key(self, key):
        return False

    def on_wheel(self, up):
        pass

    def on_swipe(self, direction):
        pass