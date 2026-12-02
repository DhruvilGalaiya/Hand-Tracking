"""
GestureController.py  (all-in-one gesture control)
--------------------------------------------------
One webcam, one hand, many features. The app looks at WHICH fingers are up
to decide what you want to do, then uses the hand's movement / pinch to do it.

  Gesture (fingers up)                    Action
  --------------------------------------  -------------------------------------
  Thumb + Index           (pinch)         VOLUME      - pinch distance = level
  Thumb + Index + Pinky   (pinch)         BRIGHTNESS  - pinch distance = level
  Index only                              MOUSE       - move the cursor
  Index + Middle, tap tips together       LEFT CLICK  (tap twice = double click)
  Index + Pinky  ("rock" sign), hold      RIGHT CLICK
  Index + Middle + Ring, move up/down     SCROLL      - like a joystick
  Open palm, swipe left / right           PREVIOUS / NEXT TAB
  Open palm, swipe up                     SWITCH WINDOW (Alt+Tab / Cmd+Tab)
  Open palm, swipe down                   SHOW DESKTOP
  Thumbs up, hold                         PLAY / PAUSE media
  Thumb + Pinky ("call me"), hold         MUTE / UNMUTE
  Pinky only, hold                        SCREENSHOT (saved to ./screenshots)
  Fist                                    Idle - nothing happens

Keyboard (in the video window):
  q = quit      p = pause / resume gesture control      h = show / hide help

Needs HandTrackingModule.py and SystemControls.py in the same folder.
"""

import time
from collections import deque

import cv2
import numpy as np

import HandTrackingModule as htm
from SystemControls import Actions, BrightnessController, VolumeController

# ============================ Settings ============================ #
CAM_W, CAM_H = 1280, 720
FRAME_MARGIN = 150          # px border of the camera image that maps to the screen edge
MOUSE_SMOOTHING = 5         # higher = smoother but slower cursor
STABLE_FRAMES = 4           # a finger pattern must be seen this many frames in a row

PINCH_MIN, PINCH_MAX = 0.25, 1.6    # thumb-index distance / hand size -> 0..100 %
CLICK_CLOSE, CLICK_OPEN = 0.22, 0.35  # index-middle distance / hand size (hysteresis)

SCROLL_DEADZONE = 0.15      # how far (in hand sizes) you must move before scrolling starts
SCROLL_INTERVAL = 0.08      # seconds between scroll ticks

SWIPE_DISTANCE = 0.18       # fraction of the frame width / height for a swipe
SWIPE_TIME = 0.45           # the swipe must happen within this many seconds
SWIPE_COOLDOWN = 1.0

HOLD_TIME = {"RIGHT_CLICK": 0.4, "PLAY_PAUSE": 0.8, "MUTE": 0.8, "SCREENSHOT": 1.0}
ACTION_COOLDOWN = 1.2       # seconds before the same hold gesture may fire again
# ================================================================== #

# Finger pattern [thumb, index, middle, ring, pinky] -> mode name
GESTURES = {
    (1, 1, 0, 0, 0): "VOLUME",
    (1, 1, 0, 0, 1): "BRIGHTNESS",
    (0, 1, 0, 0, 0): "MOUSE",
    (0, 1, 1, 0, 0): "CLICK",
    (0, 1, 0, 0, 1): "RIGHT_CLICK",
    (0, 1, 1, 1, 0): "SCROLL",
    (1, 1, 1, 1, 1): "PALM",
    (1, 0, 0, 0, 0): "PLAY_PAUSE",
    (1, 0, 0, 0, 1): "MUTE",
    (0, 0, 0, 0, 1): "SCREENSHOT",
    (0, 0, 0, 0, 0): "IDLE",
}

HELP_LINES = [
    "Thumb+Index pinch : Volume",
    "Thumb+Index+Pinky : Brightness",
    "Index             : Move mouse",
    "Index+Middle tap  : Left click",
    "Index+Pinky hold  : Right click",
    "3 fingers up/down : Scroll",
    "Palm swipe L/R    : Prev/Next tab",
    "Palm swipe Up/Dn  : Switch window/Desktop",
    "Thumbs up hold    : Play/Pause",
    "Thumb+Pinky hold  : Mute",
    "Pinky hold        : Screenshot",
    "Fist              : Idle",
    "[p] pause  [h] help  [q] quit",
]


def classify(fingers, current_mode=None):
    """
    Turn a finger pattern into a mode.

    VOLUME / BRIGHTNESS are 'sticky': while pinching, the index finger often
    bends enough to look folded, so we stay in the mode as long as middle and
    ring stay down and the pinky doesn't change. This prevents a pinch at 0 %
    from being mistaken for a thumbs-up.
    """
    if not fingers:
        return None
    if current_mode in ("VOLUME", "BRIGHTNESS") and fingers[2] == 0 and fingers[3] == 0:
        if fingers[0] == 1 and fingers[4] == (1 if current_mode == "BRIGHTNESS" else 0):
            return current_mode
    return GESTURES.get(tuple(fingers), None)


class Stabilizer:
    """Only switch mode after the same raw result was seen N frames in a row."""

    def __init__(self, n):
        self.history = deque(maxlen=n)
        self.value = None

    def update(self, raw):
        self.history.append(raw)
        if len(self.history) == self.history.maxlen and len(set(self.history)) == 1:
            self.value = raw
        return self.value

    def reset(self):
        self.history.clear()
        self.value = None


class HoldTrigger:
    """Fires once when a gesture has been held for `duration` seconds."""

    def __init__(self):
        self.mode = None
        self.start = 0.0
        self.fired = False
        self.last_fire = {}

    def update(self, mode, duration):
        """Returns (fire_now, progress 0..1)."""
        now = time.time()
        if mode != self.mode:
            self.mode, self.start, self.fired = mode, now, False
        if self.fired:
            return False, 1.0
        progress = min(1.0, (now - self.start) / duration)
        if progress >= 1.0 and now - self.last_fire.get(mode, 0) > ACTION_COOLDOWN:
            self.fired = True
            self.last_fire[mode] = now
            return True, 1.0
        return False, progress


class SwipeDetector:
    """Detects fast palm movements left / right / up / down."""

    def __init__(self):
        self.points = deque()
        self.last_swipe = 0.0

    def reset(self):
        self.points.clear()

    def update(self, x, y, w, h):
        now = time.time()
        self.points.append((now, x, y))
        while self.points and now - self.points[0][0] > SWIPE_TIME:
            self.points.popleft()
        if now - self.last_swipe < SWIPE_COOLDOWN or len(self.points) < 3:
            return None

        _, x0, y0 = self.points[0]
        dx, dy = (x - x0) / w, (y - y0) / h
        direction = None
        if abs(dx) > SWIPE_DISTANCE and abs(dx) > abs(dy) * 1.5:
            direction = "RIGHT" if dx > 0 else "LEFT"
        elif abs(dy) > SWIPE_DISTANCE and abs(dy) > abs(dx) * 1.5:
            direction = "DOWN" if dy > 0 else "UP"
        if direction:
            self.last_swipe = now
            self.points.clear()
        return direction


class GestureController:
    def __init__(self):
        self.detector = htm.handDetector(maxHands=1, detectionCon=0.75, trackCon=0.6)
        self.volume = VolumeController()
        self.brightness = BrightnessController()
        try:
            self.screen_w, self.screen_h = Actions.screen_size()
        except Exception as e:
            print(f"[Mouse] pyautogui not available, mouse features disabled: {e}")
            self.screen_w = self.screen_h = None

        self.stabilizer = Stabilizer(STABLE_FRAMES)
        self.hold = HoldTrigger()
        self.swipe = SwipeDetector()

        self.mode = None
        self.prev_mode = None
        self.paused = False
        self.show_help = True

        self.level = {"VOLUME": self.volume.get(), "BRIGHTNESS": self.brightness.get()}
        self.mouse_x = self.mouse_y = 0.0
        self.click_armed = True
        self.scroll_anchor = None
        self.last_scroll = 0.0

        self.message = ""
        self.message_time = 0.0

    # ------------------------------------------------------------- #
    def notify(self, text):
        print(f"[Gesture] {text}")
        self.message, self.message_time = text, time.time()

    def safe(self, func, *args):
        """Run an OS action without letting an exception kill the app."""
        try:
            return func(*args)
        except Exception as e:
            self.notify(f"Action failed: {e}")

    # ------------------------------------------------------------- #
    # Mode handlers
    # ------------------------------------------------------------- #
    def handle_level(self, img, lm, size, name):
        length, img, info = self.detector.findDistance(4, 8, img)
        ratio = length / size
        value = int(np.interp(ratio, [PINCH_MIN, PINCH_MAX], [0, 100]))
        value = 2 * round(value / 2)
        self.level[name] = value
        if name == "VOLUME":
            self.volume.set(value)
        else:
            self.brightness.set(value)
        color = (0, 255, 0) if ratio < PINCH_MIN else (255, 0, 255)
        cv2.circle(img, (info[4], info[5]), 12, color, cv2.FILLED)

    def move_mouse(self, img, x, y, h, w):
        if self.screen_w is None:
            return
        cv2.rectangle(img, (FRAME_MARGIN, FRAME_MARGIN),
                      (w - FRAME_MARGIN, h - FRAME_MARGIN), (255, 0, 255), 2)
        sx = np.interp(x, (FRAME_MARGIN, w - FRAME_MARGIN), (0, self.screen_w))
        sy = np.interp(y, (FRAME_MARGIN, h - FRAME_MARGIN), (0, self.screen_h))
        # Exponential smoothing so the cursor doesn't shake
        self.mouse_x += (sx - self.mouse_x) / MOUSE_SMOOTHING
        self.mouse_y += (sy - self.mouse_y) / MOUSE_SMOOTHING
        self.safe(Actions.move_mouse, self.mouse_x, self.mouse_y)
        cv2.circle(img, (x, y), 12, (255, 0, 255), cv2.FILLED)

    def handle_click(self, img, lm, size, h, w):
        length, img, info = self.detector.findDistance(8, 12, img, draw=False)
        ratio = length / size
        if ratio > CLICK_OPEN:
            self.click_armed = True
        if ratio < CLICK_CLOSE:
            cv2.circle(img, (info[4], info[5]), 15, (0, 255, 0), cv2.FILLED)
            if self.click_armed and self.screen_w is not None:
                self.click_armed = False
                self.safe(Actions.click, "left")
                self.notify("Left click")
        else:
            # Only move while the fingers are apart, so clicking doesn't nudge the cursor
            self.move_mouse(img, info[4], info[5], h, w)
            cv2.line(img, (info[0], info[1]), (info[2], info[3]), (255, 0, 255), 3)

    def handle_scroll(self, img, lm, size, w):
        y = lm[12][2]
        if self.scroll_anchor is None:
            self.scroll_anchor = y
        offset = (self.scroll_anchor - y) / size  # >0 hand moved up
        cv2.line(img, (w - 60, self.scroll_anchor), (w - 60, y), (0, 200, 255), 6)
        cv2.circle(img, (w - 60, self.scroll_anchor), 10, (0, 200, 255), cv2.FILLED)
        if abs(offset) > SCROLL_DEADZONE and time.time() - self.last_scroll > SCROLL_INTERVAL:
            notches = int(np.clip(round((abs(offset) - SCROLL_DEADZONE) * 6) + 1, 1, 6))
            self.safe(Actions.scroll, notches if offset > 0 else -notches)
            self.last_scroll = time.time()

    def handle_palm(self, img, lm, h, w):
        cx, cy = lm[9][1], lm[9][2]
        cv2.circle(img, (cx, cy), 18, (0, 255, 255), cv2.FILLED)
        direction = self.swipe.update(cx, cy, w, h)
        if direction == "RIGHT":
            self.safe(Actions.next_tab)
            self.notify("Next tab  >>")
        elif direction == "LEFT":
            self.safe(Actions.prev_tab)
            self.notify("<<  Previous tab")
        elif direction == "UP":
            self.safe(Actions.switch_window)
            self.notify("Switch window")
        elif direction == "DOWN":
            self.safe(Actions.show_desktop)
            self.notify("Show desktop")

    def handle_hold(self, img, lm, size):
        mode = self.mode
        # A thumbs-up must have the thumb clearly away from the index finger
        if mode == "PLAY_PAUSE":
            length, _, _ = self.detector.findDistance(4, 8, draw=False)
            if length / size < 0.6:
                self.hold.update(None, 1)  # restart the timer
                return
        fire, progress = self.hold.update(mode, HOLD_TIME[mode])
        # Progress ring around the wrist
        cx, cy = lm[0][1], lm[0][2]
        cv2.ellipse(img, (cx, cy), (35, 35), -90, 0, int(360 * progress), (0, 255, 0), 5)
        if not fire:
            return
        if mode == "RIGHT_CLICK" and self.screen_w is not None:
            self.safe(Actions.click, "right")
            self.notify("Right click")
        elif mode == "PLAY_PAUSE":
            self.safe(Actions.play_pause)
            self.notify("Play / Pause")
        elif mode == "MUTE":
            self.safe(self.volume.toggle_mute)
            self.notify("Mute toggled")
        elif mode == "SCREENSHOT":
            path = self.safe(Actions.screenshot)
            if path:
                self.notify(f"Screenshot saved: {path}")

    # ------------------------------------------------------------- #
    # Drawing
    # ------------------------------------------------------------- #
    def draw_hud(self, img, fps):
        h, w, _ = img.shape
        # Top bar
        cv2.rectangle(img, (0, 0), (w, 50), (40, 40, 40), cv2.FILLED)
        status = "PAUSED (press p)" if self.paused else (self.mode or "No hand")
        cv2.putText(img, f"Mode: {status}", (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 1,
                    (0, 0, 255) if self.paused else (0, 255, 0), 2)
        cv2.putText(img, f"FPS: {int(fps)}", (w - 150, 35), cv2.FONT_HERSHEY_SIMPLEX, 1,
                    (255, 255, 255), 2)

        # Volume + brightness bars (always visible)
        for i, (name, color) in enumerate((("VOLUME", (255, 0, 0)), ("BRIGHTNESS", (0, 215, 255)))):
            x = 30 + i * 70
            value = self.level[name]
            top = int(np.interp(value, [0, 100], [450, 150]))
            cv2.rectangle(img, (x, 150), (x + 35, 450), color, 4 if self.mode == name else 2)
            cv2.rectangle(img, (x, top), (x + 35, 450), color, cv2.FILLED)
            cv2.putText(img, f"{value}%", (x - 5, 480), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
            cv2.putText(img, "VOL" if name == "VOLUME" else "BRT", (x, 140),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        # Help panel
        if self.show_help:
            x0, y0 = w - 430, 70
            overlay = img.copy()
            cv2.rectangle(overlay, (x0 - 10, y0 - 10), (w - 10, y0 + 22 * len(HELP_LINES)), (0, 0, 0), cv2.FILLED)
            cv2.addWeighted(overlay, 0.5, img, 0.5, 0, img)
            for i, line in enumerate(HELP_LINES):
                cv2.putText(img, line, (x0, y0 + 12 + i * 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                            (255, 255, 255), 1)

        # Last action message (fades after 2 s)
        if self.message and time.time() - self.message_time < 2:
            cv2.putText(img, self.message, (30, h - 30), cv2.FONT_HERSHEY_SIMPLEX, 1.1,
                        (0, 255, 255), 3)

    # ------------------------------------------------------------- #
    def process(self, img):
        h, w, _ = img.shape
        img = self.detector.findHands(img)
        lm, _ = self.detector.findPosition(img, draw=False)

        if not lm or self.paused:
            self.mode = None
            self.stabilizer.reset()
        else:
            fingers = self.detector.fingersUp()
            self.mode = self.stabilizer.update(classify(fingers, self.mode))
            cv2.putText(img, str(fingers), (15, h - 80), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)

        # Reset per-mode state whenever the mode changes
        if self.mode != self.prev_mode:
            self.scroll_anchor = None
            self.click_armed = True
            self.swipe.reset()
            self.hold.update(None, 1)
            self.prev_mode = self.mode

        if lm and self.mode:
            size = max(self.detector.handSize(), 1)
            if self.mode in ("VOLUME", "BRIGHTNESS"):
                self.handle_level(img, lm, size, self.mode)
            elif self.mode == "MOUSE":
                self.move_mouse(img, lm[8][1], lm[8][2], h, w)
            elif self.mode == "CLICK":
                self.handle_click(img, lm, size, h, w)
            elif self.mode == "SCROLL":
                self.handle_scroll(img, lm, size, w)
            elif self.mode == "PALM":
                self.handle_palm(img, lm, h, w)
            elif self.mode in HOLD_TIME:
                self.handle_hold(img, lm, size)
        return img

    def run(self):
        cap = cv2.VideoCapture(0)
        cap.set(3, CAM_W)
        cap.set(4, CAM_H)
        pTime = 0
        while True:
            success, img = cap.read()
            if not success:
                print("Could not read from the webcam.")
                break
            img = cv2.flip(img, 1)
            img = self.process(img)

            cTime = time.time()
            fps = 1 / (cTime - pTime) if pTime else 0
            pTime = cTime
            self.draw_hud(img, fps)

            cv2.imshow("Gesture Controller", img)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("p"):
                self.paused = not self.paused
                self.notify("Paused" if self.paused else "Resumed")
            if key == ord("h"):
                self.show_help = not self.show_help

        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    GestureController().run()
