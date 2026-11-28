"""remote_input.py - Lecture de la telecommande (2 boutons = 2 touches clavier HID).

La telecommande se comporte comme un clavier : Next ~ PageDown, Previous ~ PageUp (en general).
Les codes reels sont mesures avec identify_keys.py et enregistres dans keymap.json.
  Next     -> "left"  (clic gauche)
  Previous -> "right" (clic droit)

Deux sources d'evenements, utilisees ensemble (l'anti-rebond supprime les doublons) :
  - cv2.waitKeyEx : marche quand la fenetre OpenCV a le focus ;
  - pynput (ecoute globale) : marche meme sans focus (utile avec le projecteur en plein ecran).
"""
import json
import os
import queue
import time
import config as C


class RemoteInput:
    def __init__(self):
        km = {k: list(v) for k, v in C.DEFAULT_KEYMAP.items()}
        saved = {}
        if os.path.exists(C.KEYMAP_FILE):
            try:
                with open(C.KEYMAP_FILE) as f:
                    saved = json.load(f)
            except (OSError, ValueError):
                print("keymap.json illisible : codes par defaut utilises")
        # codes mesures = prioritaires ; les codes par defaut restent actifs (union), sauf conflit
        for k in km:
            km[k] = list(dict.fromkeys(km[k] + list(saved.get(k, []))))
        for a, b in (("left", "right"), ("right", "left")):
            for c in saved.get(f"{a}_codes", []):
                if c in km[f"{b}_codes"]:
                    km[f"{b}_codes"].remove(c)
            for n in saved.get(f"{a}_names", []):
                if n in km[f"{b}_names"]:
                    km[f"{b}_names"].remove(n)
        self.codes = {"left": set(km["left_codes"]) | {ord('n')},      # 'n' / 'p' : touches de secours
                      "right": set(km["right_codes"]) | {ord('p')}}    # toujours actives (test clavier)
        self.names = {"left": {n.lower() for n in km["left_names"]} | {"n"},
                      "right": {n.lower() for n in km["right_names"]} | {"p"}}
        self.q = queue.Queue()
        self.last = {"left": 0.0, "right": 0.0}
        self.listener = None
        if C.REMOTE_BACKEND in ("auto", "pynput"):
            self._start_pynput()

    def _start_pynput(self):
        try:
            from pynput import keyboard
        except ImportError:
            print("pynput non installe (pip install pynput) : la telecommande ne marchera que "
                  "quand la fenetre OpenCV a le focus.")
            return

        def on_press(key):
            ch = getattr(key, "char", None)
            name = (ch if ch else str(key).replace("Key.", "")).lower()
            for ev in ("left", "right"):
                if name in self.names[ev]:
                    self.q.put(ev)

        try:
            self.listener = keyboard.Listener(on_press=on_press)
            self.listener.start()
        except Exception as e:                       # ex. Wayland / permissions macOS
            print("pynput indisponible :", e)
            self.listener = None

    def poll(self, cv_key=-1):
        """Retourne la liste d'evenements ("left"/"right") depuis le dernier appel."""
        events = []
        if C.REMOTE_BACKEND in ("auto", "opencv") and cv_key not in (-1, None):
            for ev in ("left", "right"):
                if cv_key in self.codes[ev]:
                    events.append(ev)
        while not self.q.empty():
            events.append(self.q.get())
        now, out = time.time(), []
        for ev in events:                       # anti-rebond / anti-repetition
            if now - self.last[ev] >= C.CLICK_DEBOUNCE:
                self.last[ev] = now
                out.append(ev)
        return out

    def stop(self):
        if self.listener:
            self.listener.stop()
