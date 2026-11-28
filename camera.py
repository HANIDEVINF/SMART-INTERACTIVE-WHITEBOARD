"""camera.py - Acquisition video (OpenCV est autorise pour la capture)."""
import sys
import cv2


class Camera:
    def __init__(self, index, width, height):
        # Sous Windows, DirectShow s'ouvre plus vite et plus fiablement que le backend par defaut.
        backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform.startswith("win") else [cv2.CAP_ANY]
        self.cap = None
        for be in backends:
            cap = cv2.VideoCapture(index, be)
            if cap.isOpened():
                self.cap = cap
                break
            cap.release()
        if self.cap is None:
            raise RuntimeError(f"Impossible d'ouvrir la camera {index} (essayer --camera 1)")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)      # moins de latence (pointeur en retard sinon)
        for _ in range(5):                            # laisse l'exposition se stabiliser
            self.cap.read()

    def read(self):
        """Retourne une image BGR (H,W,3) uint8, ou None si echec."""
        ok, frame = self.cap.read()
        return frame if ok else None

    def release(self):
        self.cap.release()
