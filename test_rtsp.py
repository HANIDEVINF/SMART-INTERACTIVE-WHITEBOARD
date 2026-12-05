# test_rtsp.py : teste le flux de la camera SANS l'application (python test_rtsp.py)
import os
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS",
                      "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay")
import sys
import cv2
import config

url = sys.argv[1] if len(sys.argv) > 1 else config.RTSP_DEFAUT
print("Opening:", url)
cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG,
                       [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 8000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 8000])
if not cap.isOpened():
    sys.exit("FAILED to open. Run: ping 10.0.211.200   and   Test-NetConnection 10.0.211.200 -Port 554")
while True:
    ok, img = cap.read()
    if not ok:
        print("No frame"); break
    cv2.imshow("RTSP test (q = quit)", cv2.resize(img, (960, int(img.shape[0] * 960 / img.shape[1]))))
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break
cap.release()
cv2.destroyAllWindows()
