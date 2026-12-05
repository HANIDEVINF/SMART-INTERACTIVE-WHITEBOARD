# ============================================================
# hand_actions.py : gestes d'ACTION de la main (sans Qt, sans MediaPipe)
#   - dessin     : index seul leve (POINTING, pouce replie)
#   - zoom       : pouce + index leves, les 3 autres doigts replies
#                  (l'ecart pouce-index pilote le zoom)
#   - navigation : 2 doigts (index+majeur) = page suivante
#                  3 doigts (index+majeur+annulaire) = page precedente
# Entree : HandState (hand_tracking.py), deja filtre et stabilise.
# Rien n'est reconnu a nouveau : on reutilise s.fingers, s.gesture, s.pinch.
#
#   actions = ActionsMain()
#   a = actions.update(etat_ou_None, time.monotonic())
# ============================================================
from dataclasses import dataclass
from hand_gestures import POINTING, UNKNOWN

SUIVANT, PRECEDENT = "suivant", "precedent"

# ---- reglages ----
MAINTIEN_NAV_S = 0.7        # le geste de navigation doit etre tenu ce temps
COOLDOWN_NAV_S = 1.2        # pause apres une navigation (anti-repetition)
TOLERANCE_NAV_S = 0.15      # perte de geste toleree pendant le maintien
ZOOM_ENGAGE_S = 0.30        # pose "pouce+index" tenue avant de commencer le zoom
ZOOM_RELACHE_S = 0.40       # pose perdue plus longtemps que ca : fin du zoom
ZOOM_PAUSE_DESSIN_S = 0.50  # pas de dessin juste apres un zoom
PINCE_MIN_REF = 0.35        # evite un rapport enorme si on commence presque pince
LISSAGE_PINCE = 0.4         # 0..1 : plus grand = plus reactif


class Debounce:
    """Booleen stable : passe a True apres on_s de condition vraie,
    retombe a False apres off_s de condition fausse."""

    def __init__(self, on_s=0.0, off_s=0.2):
        self.on_s, self.off_s = on_s, off_s
        self.etat, self._depuis = False, None

    def reset(self):
        self.etat, self._depuis = False, None

    def update(self, cond, t):
        if cond == self.etat:
            self._depuis = None
        else:
            if self._depuis is None:
                self._depuis = t
            if t - self._depuis >= (self.on_s if cond else self.off_s):
                self.etat, self._depuis = cond, None
        return self.etat


@dataclass
class Actions:
    dessin: bool = False         # index seul : le stylo ecrit
    zoom: bool = False           # zoom en cours
    zoom_debut: bool = False     # True une seule fois, au debut du zoom
    echelle: float = 1.0         # ecart pouce-index / ecart au debut du zoom
    nav: str = None              # SUIVANT / PRECEDENT, une seule fois par geste
    nav_pose: str = None         # geste de navigation en cours de maintien
    nav_prog: float = 0.0        # progression du maintien 0..1
    occupe: bool = False         # zoom / navigation : pas de clic par maintien


def _poses(s):
    """(pose_zoom, pose_dessin, pose_nav) pour un HandState (ou None)."""
    if s is None or s.predicted or s.gesture == UNKNOWN:
        return False, False, None
    f = tuple(bool(v) for v in s.fingers)       # pouce, index, majeur, annulaire, auriculaire
    zoom = f == (True, True, False, False, False)
    dessin = s.gesture == POINTING and not f[0]
    nav = None
    if f[1] and f[2] and not f[4]:               # le pouce ne compte pas
        nav = PRECEDENT if f[3] else SUIVANT
    return zoom, dessin, nav


class ActionsMain:
    def __init__(self, maintien_s=MAINTIEN_NAV_S, cooldown_s=COOLDOWN_NAV_S):
        self.maintien_s, self.cooldown_s = maintien_s, cooldown_s
        self.d_zoom = Debounce(ZOOM_ENGAGE_S, ZOOM_RELACHE_S)
        self.d_dessin = Debounce(0.08, 0.25)
        self.reset()

    def reset(self):
        self.d_zoom.reset()
        self.d_dessin.reset()
        self._pince = self._ref = None
        self._fin_zoom = -1e9
        self._pose = self._debut = None
        self._vu = self._pret = -1e9
        self._declenche = False

    # ---------------- navigation ----------------
    def _navigation(self, pose, t):
        if pose != self._pose:
            if pose is None and self._pose is not None and t - self._vu < TOLERANCE_NAV_S:
                pass                                   # perte breve : on garde la pose
            else:
                self._pose, self._debut, self._declenche = pose, t, False
        if pose is not None:
            self._vu = t
        if self._pose is None or self._declenche:
            return None, self._pose, 0.0
        depart = max(self._debut, self._pret)          # le maintien compte apres le cooldown
        prog = min(max((t - depart) / self.maintien_s, 0.0), 1.0)
        if prog >= 1.0:
            self._declenche, self._pret = True, t + self.cooldown_s
            return self._pose, self._pose, 1.0
        return None, self._pose, prog

    # ---------------- mise a jour ----------------
    def update(self, s, t):
        pose_zoom, pose_dessin, pose_nav = _poses(s)
        if s is not None and not s.predicted:
            p = float(s.pinch)
            self._pince = p if self._pince is None else \
                (1 - LISSAGE_PINCE) * self._pince + LISSAGE_PINCE * p

        avant = self.d_zoom.etat
        zoom = self.d_zoom.update(pose_zoom, t)
        a = Actions(zoom=zoom)
        if zoom and not avant:
            a.zoom_debut = True
            self._ref = max(self._pince or 1.0, PINCE_MIN_REF)
        if avant and not zoom:
            self._fin_zoom = t
        if zoom and self._ref:
            a.echelle = max(self._pince, 1e-3) / self._ref

        bloque = zoom or (t - self._fin_zoom < ZOOM_PAUSE_DESSIN_S)
        a.dessin = self.d_dessin.update(pose_dessin and not bloque, t) and not bloque

        if zoom:                                       # pas de navigation pendant un zoom
            pose_nav = None
        a.nav, a.nav_pose, a.nav_prog = self._navigation(pose_nav, t)
        a.occupe = zoom or (t - self._fin_zoom < ZOOM_PAUSE_DESSIN_S) or a.nav_pose is not None
        return a