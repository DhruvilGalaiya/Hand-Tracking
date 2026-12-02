# Computer Vision Hand-Tracking
A computer vision application that lets you control your computer with hand gestures through a webcam, built with Python, OpenCV and MediaPipe.

It started as a **Volume Controller** (pinch your thumb and index finger to change the volume) and now also includes an **all-in-one Gesture Controller** for brightness, mouse movement, clicks, scrolling, tab switching, media control, screenshots and more.

## 📂 Project Structure (File Guide)

| File | Run it? | What it does |
|------|---------|--------------|
| **`VolumeControl.py`** | ✅ Yes | The original project. Pinch your thumb and index finger to set the system volume. Shows a live volume bar, percentage and FPS. |
| **`GestureController.py`** | ✅ Yes | All-in-one controller. Picks a feature from **which fingers are up** (see the gesture table below). |
| `HandTrackingModule.py` | ❌ Helper | Detects hands and landmarks with MediaPipe; gives `findHands()`, `findPosition()`, `fingersUp()`, `findDistance()`. Run it directly only to test your webcam. |
| `SystemControls.py` | ❌ Helper | Talks to the OS: volume (pycaw on Windows, `osascript` on macOS, `pactl` on Linux), brightness, mouse and keyboard. |
| `requirements.txt` | — | Python libraries to install. |

*Keep all `.py` files in the same folder or the project will not work.*

## ✋ Gestures (`GestureController.py`)

Fingers are listed as **[thumb, index, middle, ring, pinky]** (1 = up).

| Gesture | Fingers | Action |
|---------|---------|--------|
| 🤏 Thumb + index pinch | `1 1 0 0 0` | **Volume**: distance between thumb and index sets the volume |
| 🤏 Thumb + index pinch, pinky up | `1 1 0 0 1` | **Brightness**: distance between thumb and index sets the screen brightness |
| ☝️ Index finger | `0 1 0 0 0` | **Move the mouse** |
| ✌️ Index + middle, tap the tips together | `0 1 1 0 0` | **Left click** (tap twice to double-click) |
| 🤘 Index + pinky ("rock"), hold | `0 1 0 0 1` | **Right click** |
| 🤟 Three fingers, move hand up / down | `0 1 1 1 0` | **Scroll**, like a joystick: further from the start point = faster |
| 🖐️ Open palm, swipe right / left | `1 1 1 1 1` | **Next / previous tab** (Ctrl+Tab / Ctrl+Shift+Tab) |
| 🖐️ Open palm, swipe up | `1 1 1 1 1` | **Switch window** (Alt+Tab, Cmd+Tab on macOS) |
| 🖐️ Open palm, swipe down | `1 1 1 1 1` | **Show desktop** |
| 👍 Thumbs up, hold | `1 0 0 0 0` | **Play / pause** media |
| 🤙 Thumb + pinky ("call me"), hold | `1 0 0 0 1` | **Mute / unmute** |
| Pinky only, hold | `0 0 0 0 1` | **Screenshot**, saved to `./screenshots/` |
| ✊ Fist | `0 0 0 0 0` | Idle: nothing happens (use this to rest) |

"Hold" gestures show a green progress ring around your wrist and fire once it is full.

**Keyboard shortcuts** (with the video window selected): `q` quit · `p` pause/resume gesture control · `h` show/hide the on-screen help.

## 🚀 Key Features
*   **Computer Vision**: Uses OpenCV and MediaPipe to track your hand. No special hardware needed.
*   **Real-time Interaction**: Volume and brightness follow your fingers instantly.
*   **Works at any distance**: pinch distances are divided by the size of your hand, so you don't need to sit at a fixed distance from the camera.
*   **Works with a tilted hand**: finger-up detection compares distances to the wrist instead of only looking at up/down.
*   **No accidental triggers**: a finger pattern must stay the same for a few frames before the mode changes, clicks need you to open your fingers again before the next click, and one-time actions need you to hold the gesture.
*   **Visual Feedback**: Volume and brightness bars, current mode, FPS, last action and a help panel on screen.
*   **Cross-platform**: Windows, macOS and Linux. Features whose library is missing are turned off instead of crashing the app.

## 🛠️ How to Run
1.  Install the required libraries:
    ```bash
    pip install -r requirements.txt
    ```
    (or manually: `pip install opencv-python mediapipe==0.10.14 numpy pyautogui screen-brightness-control pycaw`)
2.  Make sure all the `.py` files are in the same folder.
3.  Run the original volume controller:
    ```bash
    python VolumeControl.py
    ```
    or the all-in-one gesture controller:
    ```bash
    python GestureController.py
    ```

## ⚙️ Tuning
The settings at the top of `GestureController.py` can be changed, for example:
* `MOUSE_SMOOTHING`: higher means a smoother but slower cursor.
* `FRAME_MARGIN`: how much of the camera image's border maps to the screen edge. A larger value means less hand movement is needed.
* `PINCH_MIN` / `PINCH_MAX`: pinch range for 0 % and 100 %.
* `HOLD_TIME`: how long each hold gesture must be held.

## 💡 Tips
* Use good, even lighting and keep your palm facing the camera.
* Make a **fist** whenever you want to rest your hand without triggering anything.
* On macOS, give your terminal **Camera** and **Accessibility** permissions (System Settings → Privacy & Security) so it can read the webcam and move the mouse.
* On Linux, volume uses `pactl` (PulseAudio/PipeWire). Brightness may need extra permissions on laptops.
* Moving the real mouse into a screen corner stops pyautogui (built-in fail-safe).

## Important Note ##
Make sure to run this project on Python version **"3.9"** (3.8–3.11 also work). Newer MediaPipe releases (0.10.30+) removed the `mp.solutions` API, which is why `mediapipe==0.10.14` is pinned.
