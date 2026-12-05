# ============================================================
# main.py : POINT D'ENTREE  ->  python main.py
# Installation : pip install -r requirements.txt
# ============================================================
import os
# RTSP en TCP + faible latence : doit etre defini AVANT le premier "import cv2"
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS",
                      "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay")
import sys
from PySide6.QtWidgets import QApplication
from interface import theme
from interface.app import FenetrePrincipale


def main():
    app = QApplication(sys.argv)
    theme.charger_polices()                 # polices du dossier assets/fonts
    app.setStyleSheet(theme.feuille_de_style())
    fenetre = FenetrePrincipale()
    fenetre.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
