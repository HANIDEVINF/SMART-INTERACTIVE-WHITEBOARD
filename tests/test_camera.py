"""Camera sources: PC camera, Dahua / Alhua IP camera (RTSP), old settings."""
import os
import sys
import threading
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.camera import Camera, dahua_url, describe_source, mask_url, source_from_settings  # noqa: E402


class CameraSourceTests(unittest.TestCase):
    def test_dahua_url_encodes_password(self):
        u = dahua_url("192.168.1.108", "admin", "p@ss:w/rd#1")
        self.assertEqual(u, "rtsp://admin:p%40ss%3Aw%2Frd%231@192.168.1.108:554/cam/realmonitor?channel=1&subtype=0")
        self.assertTrue(dahua_url("10.0.0.5", substream=True).endswith("subtype=1"))

    def test_ip_with_quotes_or_spaces(self):
        good = dahua_url("10.0.211.200", "admin", "pw")
        self.assertEqual(dahua_url(' 10.0.211.200" ', "admin", "pw"), good)
        self.assertEqual(dahua_url("'10.0.211.200'", "admin", "pw"), good)
        self.assertEqual(dahua_url("rtsp://10.0.211.200:554/x", "admin", "pw"), good)

    def test_mask_hides_password(self):
        m = mask_url(dahua_url("192.168.1.108", "admin", "secret"))
        self.assertNotIn("secret", m)
        self.assertIn("admin:****@192.168.1.108", m)
        self.assertEqual(mask_url("http://192.168.1.20:8080/video"), "http://192.168.1.20:8080/video")

    def test_sources_from_settings(self):
        self.assertEqual(source_from_settings({"source": "1"}), "1")                    # old settings
        self.assertEqual(source_from_settings({"type": "pc", "index": "2"}), "2")
        self.assertEqual(source_from_settings({"type": "url", "url": "http://p/video"}), "0")   # removed type -> PC
        ip = {"type": "ip", "ip": "10.0.211.200", "user": "admin", "password": "saved"}
        self.assertIn("admin:saved@10.0.211.200", source_from_settings(ip))
        self.assertIn("admin:typed@", source_from_settings(ip, "typed"))               # session password wins
        self.assertIn("subtype=1", source_from_settings(ip))                           # sub-stream by default
        self.assertEqual(describe_source(ip), "IP camera 10.0.211.200 (sub-stream)")

    def test_env_password(self):
        os.environ["CAMERA_PASSWORD"] = "fromenv"
        try:
            self.assertIn(":fromenv@", source_from_settings({"type": "ip", "ip": "1.2.3.4"}))
        finally:
            del os.environ["CAMERA_PASSWORD"]

    def test_errors_are_explained_and_masked(self):
        c = Camera("rtsp://admin:topsecret@127.0.0.1:9/cam/realmonitor?channel=1&subtype=0")
        self.assertFalse(c.open())
        self.assertNotIn("topsecret", c.error)
        self.assertIn("VLC", c.error)
        c = Camera("no_such_video.mp4")                     # files / other addresses: not supported
        self.assertFalse(c.open())
        self.assertIn("Settings > Camera", c.error)


class FakeCapture:
    """A camera that sends a numbered picture every 5 ms (200 fps), much faster than the program reads."""

    def __init__(self):
        self.n = 0

    def read(self):
        time.sleep(0.005)
        self.n += 1
        return True, np.full((4, 4, 3), self.n % 256, np.uint8)

    def release(self):
        pass


class LatestFrameTests(unittest.TestCase):
    def test_slow_reader_always_gets_a_recent_picture(self):
        """The program is slow (100 ms per picture): it must still get the NEWEST picture,
        never an old one waiting in a queue (that was the 3-4 s delay)."""
        cam = Camera(0)
        cam.cap, cam.is_network = FakeCapture(), False
        cam.last_frame_time, cam._run = time.time(), True
        cam._thread = threading.Thread(target=cam._loop, daemon=True)
        cam._thread.start()
        try:
            for _ in range(5):
                time.sleep(0.1)                               # slow processing
                frame = None
                while frame is None:
                    ok, frame = cam.read()
                    time.sleep(0.001)
                behind = cam.cap.n - int(frame[0, 0, 0])
                self.assertLessEqual(behind, 3, f"picture {behind} frames old")
        finally:
            cam.release()


if __name__ == "__main__":
    unittest.main()
