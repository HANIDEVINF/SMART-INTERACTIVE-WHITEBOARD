"""Computer-vision and application logic of SMART BOARD.

Nothing in this package imports Qt: it only depends on NumPy (and OpenCV for
camera acquisition), so the algorithms can be tested and explained on their own.

Modules
-------
camera       camera acquisition (OpenCV VideoCapture wrapper)
image_ops    hand-written low-level image operations (colour conversion,
             thresholding, morphology, connected components, Otsu, ...)
detection    hand / pointer detection pipeline + temporal stabilisation
calibration  4-corner calibration, homography (DLT) and validation
remote       remote-control key codes -> Next / Previous actions
drawing      ink layer rasteriser (hand-written brush, lines, eraser),
             document model, undo / redo
interaction  glue logic: pointer state, mapping board -> screen, remote clicks
settings     persistent JSON settings
"""
