"""Common interface so webcam / synthetic / (later) video file are interchangeable."""


class FrameSource:
    name = "source"
    fps = 30.0
    error = ""            # human-readable reason if open() failed

    def open(self):       # -> bool
        return True

    def read(self):       # -> (ok: bool, frame: BGR uint8 ndarray or None)
        raise NotImplementedError

    def restart(self):
        pass

    def close(self):
        pass
