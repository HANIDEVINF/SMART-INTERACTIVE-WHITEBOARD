"""main.py - Point d'entree : UNE seule fenetre (l'application) ; la camera s'y affiche (page Camera, apercu d).

Usage :
  python main.py                      # camera choisie dans Settings > Camera (PC par defaut)
  python main.py --sim                # sans camera : la souris est le pointeur
  python main.py --fullscreen --projector-x 1920     # fenetre plein ecran sur le 2e ecran (projecteur)
  python main.py --camera-kind usb    # pc | usb | phone      (--camera N = index, --phone-url IP:PORT)
Raccourcis : c = calibration | d = mini-ecran camera/masque | v = coin du mini-ecran | Echap = retour | q = quitter
Souris : toujours utilisable pour regler (clic gauche = Next, clic droit = Previous, molette = zoom).
Detection : la MAIN uniquement (plus de detection par couleur).
"""
import argparse
import queue
import cv2
import numpy as np
import config as C
import camera as camlib
from app import App
from remote_input import RemoteInput
from detection import MarkerDetector
from calibration import load_mapper
from mapping import BoardMapper
from screens_camera import CalibChoiceScreen

UI_WIN = "Smart Whiteboard"


def looks_blank(frame):
    """Image 'vide' (cache ferme, camera bloquee : fond gris uni) : presque aucune difference entre voisins."""
    g = frame[::4, ::4].astype(np.int16).mean(axis=2)
    return float(np.mean(np.abs(np.diff(g, axis=1)) < 0.5)) > 0.97


def open_camera(app, settings):
    """Ouvre la camera choisie. En cas d'echec : None (l'appli reste utilisable avec la souris)."""
    app.cam_frame, app.det_pos, app.mask, app.cam_error, app.cam_blank = None, None, None, "", False
    app.cam_kind = settings["kind"]
    try:
        cam = camlib.Camera(settings)
    except Exception as e:
        app.cam_ok, app.cam_label, app.cam_key, app.cam_error = False, "No camera", "", str(e)
        return None
    app.cam_ok, app.cam_label, app.cam_key = True, cam.label, cam.key
    if app.detector is not None:
        app.detector.pos, app.detector.lost = None, 0
    return cam


def sync_zone(app):
    """Limite la detection de la main au tableau calibre (le visage hors tableau est ignore)."""
    if app.mapper is None:
        app.detector.set_zone(None)
        return
    quad = [app.mapper.to_image(p) for p in
            ((0, 0), (C.UI_W, 0), (C.UI_W, C.UI_H), (0, C.UI_H))]
    app.detector.set_zone(quad)


def show(app):
    cv2.imshow(UI_WIN, app.render())
    cv2.waitKey(1)


def run(app, remote, args):
    settings = camlib.load_settings()
    if args.camera_kind:
        settings["kind"] = args.camera_kind
    if args.camera is not None:
        settings["usb_index" if settings["kind"] == "usb" else "pc_index"] = args.camera
    if args.phone_url:
        settings.update(kind="phone", url=camlib.normalize_url(args.phone_url))

    cv2.namedWindow(UI_WIN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(UI_WIN, C.UI_W, C.UI_H)
    cv2.imshow(UI_WIN, np.zeros((C.UI_H, C.UI_W, 3), np.uint8))
    cv2.waitKey(1)
    cv2.moveWindow(UI_WIN, args.projector_x, args.projector_y)      # = position du 2e ecran (projecteur)
    if args.fullscreen:
        cv2.waitKey(100)
        cv2.setWindowProperty(UI_WIN, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    st, mouse_q = {"mouse": None}, queue.Queue()

    def on_mouse(ev, x, y, flags, param):
        st["mouse"] = (x, y)
        if ev == cv2.EVENT_LBUTTONDOWN:
            mouse_q.put(("left", x, y))
        elif ev == cv2.EVENT_RBUTTONDOWN:
            mouse_q.put(("right", x, y))
        elif ev == cv2.EVENT_MOUSEWHEEL:
            mouse_q.put(("wheel_up" if cv2.getMouseWheelDelta(flags) > 0 else "wheel_down", x, y))

    cv2.setMouseCallback(UI_WIN, on_mouse)

    app.detector = MarkerDetector()                       # detecteur de MAIN uniquement
    app.show_pip = True                                   # mini-ecran camera + masque (d = masquer, v = changer de coin)
    cam = None if args.sim else open_camera(app, settings)
    app.dwell_on = not args.sim                       # en mode souris, pas de clic par maintien
    if cam is not None:
        app.mapper = load_mapper(app.cam_key)         # ancienne calibration gardee si on fait "Back"
        app.push(CalibChoiceScreen(app))              # la calibration est TOUJOURS la 1re etape
        app.toast("Calibrate first: choose Manual or Automatic", 4)
    elif not args.sim:
        app.toast("Camera not available - mouse used as pointer (Settings > Camera)", 4)

    last_id, running = -1, True
    zone_for = None
    try:
        while running:
            if app.mapper is not zone_for:          # calibration changee -> mettre a jour la zone
                sync_zone(app)
                zone_for = app.mapper
            # 1. camera -> detection de la main (pixels image)
            if cam is not None:
                frame = cam.read()
                if frame is not None and cam.frame_id != last_id:
                    last_id = cam.frame_id
                    app.cam_frame, app.cam_frame_id = frame, last_id
                    app.cam_blank = looks_blank(frame)
                    app.det_pos, app.mask = app.detector.detect(frame)
                    app.pinch_ratio = app.detector.pinch
                if cam.lost:
                    app.cam_error = "camera stream lost"
            # 2. pointeur : image -> tableau (ou souris s'il n'y a pas de camera)
            pointer = None
            if cam is None:
                pointer = st["mouse"]
            elif app.det_pos is not None and app.mapper is not None:
                bx, by = app.mapper.to_board(app.det_pos)
                if BoardMapper.inside(bx, by, C.BOARD_MARGIN):
                    pointer = (min(max(bx, 0), C.UI_W - 1), min(max(by, 0), C.UI_H - 1))
            app.update(pointer)                                       # 3. logique + rendu
            cv2.imshow(UI_WIN, app.render())
            try:
                if cv2.getWindowProperty(UI_WIN, cv2.WND_PROP_VISIBLE) < 1:   # fenetre fermee avec la croix
                    break
            except cv2.error:
                break
            # 4. clavier, souris, telecommande
            key = cv2.waitKeyEx(1)
            consumed = app.handle_key(key) if key != -1 else False
            if key != -1 and not consumed and not app.current.captures_keys:
                if key == ord('q'):
                    break
                elif key == 27:
                    app.pop()
                elif key == ord('c'):
                    app.push(CalibChoiceScreen(app))
                elif key == ord('d'):
                    app.show_pip = not app.show_pip
                elif key == ord('v'):
                    app.pip_corner = (app.pip_corner + 1) % 4
            while not mouse_q.empty():
                ev, x, y = mouse_q.get()
                app.handle_mouse(x, y, ev)
            skip = consumed or app.current.captures_keys
            for ev in remote.poll(-1 if skip else key):               # Next/Previous -> clic au pointeur
                app.handle_event(ev)
            # 5. demandes des ecrans (changer de camera, quitter)
            for name, arg in app.pop_requests():
                if name == "quit":
                    running = False
                elif name == "camera":
                    settings.update(arg)
                    camlib.save_settings(settings)
                    if cam is not None:
                        cam.release()
                        cam = None
                    app.toast("Opening camera...", 30)
                    show(app)
                    cam, last_id = open_camera(app, settings), -1
                    app.mapper = load_mapper(app.cam_key) if cam is not None else None
                    if cam is None:
                        app.toast("Camera not available: " + app.cam_error[:70], 4)
                    elif app.mapper is None:
                        app.toast(app.cam_label + " ready - please calibrate", 3)
                    else:
                        app.toast(app.cam_label + " ready", 2)
    finally:
        if cam is not None:
            cam.release()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", action="store_true", help="sans camera : la souris est le pointeur")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--camera-kind", choices=camlib.KINDS, help="pc | usb | phone")
    ap.add_argument("--camera", type=int, default=None, help="index de la camera (pc ou usb)")
    ap.add_argument("--phone-url", default="", help="adresse du telephone, ex. 192.168.1.20:8080")
    ap.add_argument("--projector-x", type=int, default=0, help="x du 2e ecran (ex. 1920)")
    ap.add_argument("--projector-y", type=int, default=0)
    args = ap.parse_args()
    app, remote = App(), RemoteInput()
    try:
        run(app, remote, args)
    except KeyboardInterrupt:
        pass
    finally:
        remote.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()