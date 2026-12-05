# ============================================================
# dwell.py : clic par maintien (dwell). Independant de l'interface (pas de Qt).
#
#   dwell = DwellClicker(duree_s=1.0)
#   progression, clic = dwell.update(id_du_bouton_survole_ou_None, time.time())
#
# - progression : 0..1 (pour dessiner l'anneau de progression)
# - clic        : True UNE SEULE FOIS quand la duree est atteinte
# - Si la main quitte le bouton, la progression repart a zero.
# - Apres un clic, il faut quitter le bouton pour pouvoir recliquer.
# ============================================================


class DwellClicker:
    def __init__(self, duree_s=1.0, tolerance_s=0.15):
        self.duree_s = duree_s            # duree de maintien necessaire
        self.tolerance_s = tolerance_s    # perte de main tolérée sans remise a zero
        self.cible = None                 # bouton actuellement survole
        self.debut = 0.0
        self.dernier_vu = 0.0
        self.verrouille = False           # True = clic deja fait sur cette cible

    def reset(self):
        self.cible, self.verrouille = None, False

    def update(self, cible, t):
        """cible = identifiant du bouton sous le curseur (ou None).
        Retourne (progression 0..1, clic_declenche)."""
        if cible is None or cible != self.cible:
            # petite tolerance : 1-2 images sans main ne remettent pas a zero
            if self.cible is not None and cible is None and t - self.dernier_vu < self.tolerance_s:
                return self._progression(t), False
            self.cible, self.debut, self.verrouille = cible, t, False
            if cible is None:
                return 0.0, False
        self.dernier_vu = t
        if self.verrouille:
            return 1.0, False
        p = self._progression(t)
        if p >= 1.0:
            self.verrouille = True
            return 1.0, True
        return p, False

    def _progression(self, t):
        if self.cible is None:
            return 0.0
        if self.verrouille:
            return 1.0
        return min((t - self.debut) / max(self.duree_s, 1e-3), 1.0)