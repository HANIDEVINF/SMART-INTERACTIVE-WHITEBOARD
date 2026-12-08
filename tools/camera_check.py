"""Check a camera BEFORE running the whiteboard: opens it, shows the live picture, the real frame rate
and the number of reconnections. PC camera or Dahua / Alhua IP camera.

    python tools/camera_check.py                                  # camera chosen in the app settings
    python tools/camera_check.py --camera 0                       # PC / USB camera
    python tools/camera_check.py --dahua 192.168.1.108            # asks for the password (hidden)
    python tools/camera_check.py --dahua 192.168.1.108 --mainstream   # full resolution (more delay)

Keys in the window:  s = save a snapshot (camera_check.png)   q / Esc = quit
The password can also be given in the environment variable CAMERA_PASSWORD.
"""
import argparse
import getpass
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import cv2  # noqa: E402

from core import settings as app_settings  # noqa: E402
from core.camera import Camera, dahua_url, describe_source, source_from_settings  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--camera", help="PC / USB camera number")
ap.add_argument("--dahua", metavar="IP")
ap.add_argument("--cam-user", default="admin")
ap.add_argument("--mainstream", action="store_true", help="full-resolution main stream (default: sub-stream)")
ap.add_argument("--seconds", type=float, default=0, help="stop after this many seconds (0 = until you quit)")
a = ap.parse_args()

if a.dahua:
    pw = os.environ.get("CAMERA_PASSWORD") or getpass.getpass("Camera password (typing is hidden): ")
    source, what = dahua_url(a.dahua, a.cam_user, pw, substream=not a.mainstream), f"IP camera {a.dahua}"
elif a.camera is not None:
    source, what = a.camera, f"PC camera {a.camera}"
else:
    cs = app_settings.load()["camera"]
    pw = None
    if cs.get("type") == "ip" and not cs.get("password") and not os.environ.get("CAMERA_PASSWORD"):
        pw = getpass.getpass("Camera password (typing is hidden): ")
    source, what = source_from_settings(cs, pw), describe_source(cs)

print("opening:", what)
cam = Camera(source, 1280, 720)
if not cam.open():
    print("FAILED:", cam.error)
    sys.exit(1)

t0, n, last = time.time(), 0, None
while True:
    ok, f = cam.read()
    if not ok:
        time.sleep(0.003)
    else:
        n += 1
        last = f
        el = time.time() - t0
        view = f.copy()
        cv2.putText(view, "%dx%d  shown %.1f fps  camera %.1f fps  reconnects %d"
                    % (f.shape[1], f.shape[0], n / max(el, 1e-3), cam.camera_fps, cam.reconnects),
                    (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2, cv2.LINE_AA)
        cv2.imshow("camera check  (s = snapshot, q = quit)", view)
    k = cv2.waitKey(1) & 0xFF
    if k in (27, ord("q")) or (a.seconds and time.time() - t0 > a.seconds):
        break
    if k == ord("s") and last is not None:
        cv2.imwrite("camera_check.png", last)
        print("saved camera_check.png")
el = time.time() - t0
print("frames %d in %.1f s = %.1f fps, size %s" % (n, el, n / max(el, 1e-3), None if last is None else last.shape[1::-1]))
if n == 0:
    print("no picture: check the address, the user name / password and that the PC and the camera are on the same network")
cam.release()
cv2.destroyAllWindows()
