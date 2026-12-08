# Smart Interactive Whiteboard

Computer Vision project (USTHB 2026-2027, Python + NumPy). A fixed camera watches the
board, the application is projected on it, the user points with the **hand** (index
fingertip), and a two-button presentation remote clicks at the pointer: **Next = left click**, **Previous = right click**.

## Install and run

```bash
python -m pip install -r requirements.txt      # PySide6, NumPy, OpenCV, MediaPipe
python main.py                                 # camera chosen in Settings > Camera
python main.py --dahua 10.0.211.200            # Dahua IP camera, sub-stream (asks for the password)
python main.py --camera 0                      # PC / USB camera
python -m unittest discover -s tests           # tests (no camera needed)
```

The application starts on its main menu; everything else is reached from the interface.

## Demonstration checklist (project statement → where it is)

| Required | In the application | Code |
|---|---|---|
| Calibration | Settings / Calibration → *Calibrate the board*: click the 4 corners (or *Auto-detect*), the re-projected grid validates it, *Save* | `core/calibration.py` |
| Pointer tracking | green cursor follows the fingertip on every screen | `core/detection.py` |
| Coordinate mapping | image → board by homography, then board → screen | `core/calibration.py`, `core/interaction.py` |
| Both remote buttons | Next = left click, Previous = right click at the pointer; *Remote buttons* shows and learns the key codes | `core/remote.py`, `ui/main_window.py` |
| Menu + submenu | main menu → *Settings / Calibration* submenu → back | `ui/dashboard.py` |
| Free drawing | *Drawing Board*: 5 pen colours, 3 thicknesses, eraser, undo / redo, clear | `core/drawing.py`, `ui/canvas.py` |
| Image display + zoom | *Image Viewer*: load, Zoom in / out, Reset | `ui/viewer.py` |
| Teaching content | *Open Presentation*: 6-slide lesson, Previous / Next, *Annotate* a slide on the board | `ui/lesson.py`, `ui/viewer.py` |
| Usability | visible cursor, Home button on every screen, status strip | `ui/overlay.py`, `ui/main_window.py` |

### Suggested demo sequence (about 5 minutes)

1. Main menu: show the status strip (camera, pointer, calibration, remote).
2. *Settings / Calibration* (submenu) → *Calibrate the board* → 4 corners → grid → *Save*.
3. F11 (full screen). Point at the board: the cursor follows. Press **Next** on a menu
   tile (left click), show **Previous** (right click / back).
4. *Drawing Board*: **Next** = pen down, move, **Next** = pen up; change colour / thickness,
   Undo, Clear.
5. *Image Viewer*: load an image, Zoom in, Zoom out, Reset.
6. *Open Presentation*: Next / Previous slides, *Annotate* → draw on the slide.

## How it works

```
camera frame ─► pointer detection ─► tracker ─► homography ─► screen position ─► cursor
                (hand model)         (hold,      image→board    board→window
                                      jump gate,
                                      One-Euro)
remote key ─► Next / Previous ─► left / right click at the cursor position
```

### Camera (`core/camera.py`)
PC camera (OpenCV `VideoCapture`, DirectShow on Windows), IP camera (Dahua RTSP address
built from IP / user / password). OpenCV is used **only** here,
for acquisition.

**Low delay**: every live camera is read in a background thread that reads every frame and
keeps only the **newest** one; frames the program has no time for are dropped instead of
piling up (a pile-up is what makes the picture seconds late). The vision thread also sends
a picture to the interface only when the interface has shown the previous one, so Qt never
queues frames. The IP camera uses its **sub-stream** by default (704×576 instead of
2688×1520: ~10× less to decode; the hand model works at 640 px anyway). A network stream
reopens by itself after a drop.

### Calibration (`core/calibration.py`)
The 4 board corners in the image are associated with the corners of the board frame
(origin = top-left corner, pixels of the projected screen). The homography **H** (3×3, 8
unknowns) is computed by **normalised DLT**: each correspondence gives 2 linear equations,
the solution is the singular vector of the smallest singular value (SVD), with Hartley
normalisation for numerical stability. Validation: reprojection error, corner order /
convexity checks, a re-projected grid on the camera picture and an optional check point.
Mapping a point: `[u v w]ᵀ = H [x y 1]ᵀ`, board point = `(u/w, v/w)`.
*Test: our H equals OpenCV's `getPerspectiveTransform` to 1e-6 (`tests/test_core.py`).*

### Pointer detection (`core/detection.py`)

**Hand (index fingertip)**: the MediaPipe Hand Landmarker (a predefined model, Google)
returns 21 hand points; point 8 is the index tip. *Why a model*: skin-colour segmentation is
unreliable under projector light (the projected picture colours the hand and the board).
Our code around it: frame decimation to 640 px, keep only tips inside the board, choose the
hand closest to the previous pointer, and the tracker below.

**Tracker (stability)**: when the pointer is missed it is held a few frames (status *lost*,
no flicker); a **One-Euro filter** (cut-off = min_cutoff + β·speed) smooths it strongly when
still and adds little lag when it moves; a **jump gate** refuses a sudden far
jump unless 3 frames agree.

**Gestures (`core/gestures.py`)** — same rules as in the friend's version. From the 21 points:
each finger is *up* or *down* by the angle at its middle joint (≥ 155° straight, ≤ 105° bent)
and the tip farther from the wrist than that joint; the thumb by its distance to the index
base (÷ palm size). Ratios and angles only, so the hand size / distance does not matter. The
pattern must be the same 3 frames in a row to change.

| Gesture | Action |
|---|---|
| index up ALONE (thumb folded too) | **write** on the drawing board (pen / eraser); any other hand shape lifts the pen |
| thumb + index up (others folded), held 0.3 s | **zoom**: thumb-index gap now ÷ gap at the start = zoom factor (presentation, image viewer) |
| 2 fingers up (index + middle), held 0.7 s | **next** slide / image |
| 3 fingers up (index + middle + ring), held 0.7 s | **previous** slide / image |

1.2 s pause after a page change. The progress is shown above the cursor ("Next 60 %", "Zoom ×1.4").

**Drawing board without calibration** (as in the friend's version): until the board is
calibrated, on the drawing board only, the whole camera picture is the screen (picture
mirrored), so you can draw with the hand right away. The other screens use the mouse until
the board is calibrated.

**Drawing with the hand**: *Pen up / Pen down* button on the drawing bar (friend's version):
click it (or Next on the board) → pen down, the hand writes whenever it is over the board; the
line stops when the hand leaves the board. Also: index finger alone = write.

There is **no hold-to-click**: resting the pointer on a button does nothing; buttons are
clicked with the remote (Next) or the mouse.

**Camera window**: a small live camera picture in the bottom-right corner of every screen
except the main menu and Calibration, which have their own (hand points, pointer, gesture). **F8** hides / shows it.

**Mirror**: when the camera faces you (test without projector) its picture must be mirrored,
otherwise the cursor moves the opposite way to the hand. *Whole camera picture = screen*
switches the mirror on by itself; Calibration → *Mirror the camera* changes it by hand.

**Limits**: the hand must be well visible; fast motion blur loses it; parallax if the
finger is far from the board surface.

### Remote (`core/remote.py`)
A presentation remote is a USB HID keyboard. Default codes: **Page Down** (Qt key
`0x01000017`) = Next, **Page Up** (`0x01000016`) = Previous (arrow keys also accepted).
Settings → *Remote buttons* → *Learn* records the real codes of your remote (Qt key, scan
code, virtual key) and every key event is listed, to document them in the report. The key
event becomes a mouse click (left / right) sent to the widget under the cursor.

### Interface (`ui/`)
PySide6. "Paper notebook" style (off-white ruled paper, navy ink, serif titles, index cards
with a coloured top edge, large buttons) because it is projected. Main menu with one
submenu and a live **Camera** card (what the camera films, the calibrated board outline and
the detected pointer); each screen has a **Home** button and a top toolbar.
Without a remote (tests): *Mouse acts as the remote* (F9) — left / right
mouse click = Next / Previous **at the pointer position**.

## Camera setup

| Camera type (Settings → Camera) | Enter |
|---|---|
| PC camera | its number (0 = built-in, 1 / 2 = USB) |
| IP camera (Dahua, RTSP) | IP address, user, password; keep *sub-stream* ticked (less delay) |

**IP camera on an Ethernet cable**: give the PC's Ethernet port a fixed IP in the camera's
range (camera `10.0.211.200` → PC `10.0.211.10`, mask `255.255.255.0`), check with
`ping 10.0.211.200`, then *Test connection*. `tools/camera_check.py` shows the live picture
and the real frame rate.

**Still a delay?** Run `tools/camera_check.py`: it shows the frames the program receives
(*shown fps*) next to what the camera sends (*camera fps*). On the camera web page
(`http://CAMERA-IP` → Setting → Camera → Video) use H.264 (not H.265 / Smart Codec),
sub-stream 704×576 at 25 fps.

**Testing without a projector** (camera facing you, app on the laptop screen): Calibration →
*Whole camera picture = screen*, or `python main.py --dahua 10.0.211.200 --direct --mirror`.

## Code structure

```
main.py               entry point (command-line camera options)
core/                 vision + logic, no GUI (NumPy; OpenCV only for the camera)
  camera.py           acquisition: PC / IP (RTSP), threaded newest-frame reading, reconnect
  image_ops.py        own NumPy operations: grey, Otsu, morphology, connected components, polygon mask
  detection.py        hand detector (MediaPipe), tracker (hold, jump gate, One-Euro filter)
  gestures.py         fingers up / down → zoom (thumb + index), next (2 fingers), previous (3 fingers)
  calibration.py      homography (normalised DLT / SVD), validation, automatic corner detection
  interaction.py      image → board → screen, remote → click request
  remote.py           key codes → Next / Previous → left / right click
  drawing.py          own rasteriser (anti-aliased brush, DDA lines, eraser), undo / redo, sessions
  settings.py         JSON settings
  models/             hand_landmarker.task (MediaPipe model file)
ui/                   PySide6 interface
  main_window.py      screens, cursor overlay, remote → click dispatch
  dashboard.py        main menu + submenu, status strip
  workspace.py, canvas.py   whiteboard / drawing board
  viewer.py, lesson.py      image viewer, presentation + built-in lesson
  calibration_page.py       4-corner calibration
  settings_dialog.py        camera, pointer detection, remote (key learning)
  services.py         camera thread + controller (real system state)
  overlay.py, widgets.py, icons.py, theme.py   cursor, widgets, icons, style
  mini_camera.py      small camera window on every screen (F8)
tests/                test_detection (hand + tracker), test_gestures (synthetic hands), test_core (homography and image operations
                      vs OpenCV, remote), test_camera (sources, newest-frame reading)
tools/camera_check.py live camera check (shown fps vs camera fps)
```
