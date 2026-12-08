"""Computer-vision and application logic of SMART BOARD.

Nothing in this package imports Qt: it only depends on NumPy (and OpenCV for
camera acquisition), so the algorithms can be tested and explained on their own.

Modules
-------
camera       camera acquisition: PC camera, IP camera (RTSP)
image_ops    hand-written low-level image operations (grey level, Otsu
             threshold, morphology, connected components, polygon mask)
detection    pointer detection: index fingertip (MediaPipe hand model)
             + tracker (hold, jump gate, One-Euro filter)
calibration  4-corner calibration, homography (DLT) and validation
remote       remote-control key codes -> Next / Previous actions
drawing      ink layer rasteriser (hand-written brush, lines, eraser),
             document model, undo / redo
interaction  glue logic: pointer state, mapping board -> screen, remote clicks
settings     persistent JSON settings
"""
