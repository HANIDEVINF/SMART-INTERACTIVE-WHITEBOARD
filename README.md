# SMART BOARD — Smart Interactive Whiteboard

Camera-based interactive whiteboard (USTHB Computer Vision project 2026-2027).
A fixed camera films the board, a projector shows this application on it, the
presenter points with the hand holding the remote, and the two remote buttons
click at the hand position (Next = left click, Previous = right click).

## Install and run

```bash
python -m pip install -r requirements.txt      # PySide6, NumPy, OpenCV
python main.py
```

Python 3.10+ (tested with 3.13). The application starts from its interface;
nothing has to be changed in the code during the demonstration.

## Typical lesson / demo sequence

1. **Home** shows the real system status (camera, hand, calibration, remote).
2. **Calibration**: *Start Calibration*, click the 4 board corners (TL, TR, BR, BL)
   or press *Auto-detect* (the screen turns white, the corners are found).
   Check the purple grid, optionally add the centre check point, *Save Calibration*.
   It is reloaded automatically at the next start.
3. Press **F11** so the app fills the projected screen (the board frame is the
   full window), then **Start Interactive Session**.
4. Point at the board: the round cursor follows your hand.
   * Pen / eraser: **Next** starts drawing, move the hand, **Next** again lifts the pen,
     **Previous** = undo.
   * Buttons and menus: **Next** clicks the button under the hand,
     **Previous** outside the board goes back to the previous screen.
   * Presentations / image viewer: **Next** = next slide, **Previous** = previous slide.
5. **Presentations** contains a built-in 6-slide lesson; *Annotate* sends a slide
   to the whiteboard; *Present* (F5) is the minimal fullscreen mode (Esc to exit).

### Without the remote (testing)

*Mouse = remote* (sidebar, or **F9**) is on by default: while the hand is detected
on the board, **left mouse click = Next** and **right mouse click = Previous**,
applied at the **hand position** (not at the mouse position). When no hand is
detected the mouse works normally. The calibration screen always uses the real mouse.

### With the remote

Settings → *Remote control* → *Learn*, press the remote button: its Qt key code,
native scan code and virtual-key code are recorded (and every key event is listed
in the log table, to document the codes). Defaults: Page Down / Right = Next,
Page Up / Left = Previous.

## Hand tracking module (landmarks, gestures)

`core/hand_tracking/` is a standalone module (MediaPipe Hand Landmarker + NumPy
geometry): hand detection that does not take a face for a hand, 21 landmarks,
finger states, gestures OPEN / CLOSED / PARTIAL / POINTING / UNKNOWN, multi-hand
tracking and smoothing. Full explanation (in French): `docs/HAND_TRACKING.md`;
test protocol: `docs/HAND_TEST_PROTOCOL.md`.

```bash
python -m pip install -r requirements-hand.txt   # mediapipe
python tools/hand_demo.py                        # live test window
python tools/hand_record.py --list               # labelled test clips
python tools/hand_evaluate.py                    # precision / recall / F1 / FPR / FPS / latency
python -m unittest discover -s tests -v
```

It is optional in the whiteboard: Settings → Detection → Method →
*Hand landmarks (MediaPipe)* (pointer *top* = index fingertip). The skin-colour
and marker methods are unchanged; without MediaPipe the app falls back to skin colour.

## Keyboard shortcuts

| Key | Action |
|---|---|
| F11 / Esc | fullscreen on / off |
| F9 | mouse simulates the remote on / off |
| Ctrl+H | main menu |
| P, E, V, S, Z, I | pen, eraser, pointer, selection, zoom, image tool |
| Ctrl+Z / Ctrl+Y | undo / redo |
| Ctrl+S / Ctrl+O | save / open session |
| Ctrl + / Ctrl − / Ctrl 0 | zoom in / out / fit (also mouse wheel) |
| Space + drag, middle button | pan the board |
| F5, ← →, PgUp PgDn | viewer: present, previous / next |

## Code structure

```
main.py                 entry point
core/                   vision + logic, no GUI code (NumPy, OpenCV only for the camera)
  camera.py             camera acquisition (index or video file)
  image_ops.py          hand-written: colour conversion, thresholding, Otsu,
                        erosion/dilation/opening/closing, connected components,
                        polygon mask
  detection.py          hand detection pipeline + One-Euro smoothing
  calibration.py        homography by normalised DLT (SVD), validation,
                        automatic corner detection, save/load
  remote.py             key codes -> Next / Previous -> left / right click
  drawing.py            hand-written rasteriser (AA brush, DDA lines, eraser),
                        document model, undo / redo, sessions
  interaction.py        image -> board -> screen mapping, remote -> click request
  settings.py           JSON settings
ui/                     PySide6 interface
  theme.py, icons.py    palette, style sheet, vector icons
  widgets.py            buttons, cards, status panel, toasts, dialogs, video view
  services.py           camera thread + controller exposing the real system state
  main_window.py        sidebar, navigation, hand overlay, remote dispatch
  dashboard.py          home screen
  workspace.py, canvas.py   whiteboard workspace
  calibration_page.py   calibration screen
  viewer.py, lesson.py  image viewer, presentation mode, built-in lesson
  overlay.py            hand cursor overlay
  settings_dialog.py    camera / detection / remote settings, key learning
  hand_tracking/        landmark-based hand tracking + gestures (MediaPipe), see docs/
config/                 settings.json, calibration.json (created at run time), hand_tracking.json
tools/                  hand_demo, hand_record, hand_label, hand_evaluate, hand_samples
tests/                  unit tests (python -m unittest discover -s tests)
docs/                   HAND_TRACKING.md, HAND_TEST_PROTOCOL.md
sessions/               saved boards (.sbs.json + .png)
```

OpenCV is used only to open the camera (`cv2.VideoCapture`). Every image
processing and geometry step is implemented in `core/` with NumPy.
A video file path can be used as camera source (Settings → Camera) to replay
a recorded scene.
