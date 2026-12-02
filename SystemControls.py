"""
SystemControls.py
-----------------
Helper module: talks to the operating system so the gesture scripts don't
have to care whether they run on Windows, macOS or Linux.

    VolumeController   -> get / set master volume (0-100)
    BrightnessController -> get / set screen brightness (0-100)
    Actions            -> mouse moves, clicks, scrolling, hotkeys,
                          tab switching, media keys, screenshots ...

Every OS call is wrapped in try/except so a missing library only disables
that single feature instead of crashing the whole app.
"""

import os
import platform
import subprocess
import time
from datetime import datetime

SYSTEM = platform.system()  # 'Windows', 'Darwin' (macOS) or 'Linux'


# ---------------------------------------------------------------------- #
# Volume
# ---------------------------------------------------------------------- #
class VolumeController:
    """Master volume in percent (0-100). Uses pycaw on Windows."""

    def __init__(self):
        self._endpoint = None
        self._last_set = None
        self._last_time = 0.0
        self.available = True

        if SYSTEM == "Windows":
            try:
                self._endpoint = self._get_windows_endpoint()
            except Exception as e:  # pycaw missing or no audio device
                print(f"[Volume] pycaw not available: {e}")
                self.available = False

    @staticmethod
    def _get_windows_endpoint():
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        speakers = AudioUtilities.GetSpeakers()
        # Newer pycaw versions expose the endpoint directly...
        endpoint = getattr(speakers, "EndpointVolume", None)
        if endpoint is not None:
            return endpoint
        # ...older versions (the ones used with Python 3.9) need Activate().
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL

        interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(interface, POINTER(IAudioEndpointVolume))

    def get(self):
        try:
            if SYSTEM == "Windows" and self._endpoint is not None:
                return round(self._endpoint.GetMasterVolumeLevelScalar() * 100)
            if SYSTEM == "Darwin":
                out = subprocess.check_output(
                    ["osascript", "-e", "output volume of (get volume settings)"])
                return int(out.strip())
            if SYSTEM == "Linux":
                out = subprocess.check_output(
                    ["pactl", "get-sink-volume", "@DEFAULT_SINK@"]).decode()
                return int(out.split("%")[0].split()[-1])
        except Exception:
            pass
        return self._last_set if self._last_set is not None else 50

    def set(self, percent, min_interval=0.05):
        """Set volume; throttled so we don't spam the OS every frame."""
        percent = int(max(0, min(100, percent)))
        now = time.time()
        if percent == self._last_set or now - self._last_time < min_interval:
            return
        self._last_set, self._last_time = percent, now
        try:
            if SYSTEM == "Windows" and self._endpoint is not None:
                self._endpoint.SetMasterVolumeLevelScalar(percent / 100, None)
            elif SYSTEM == "Darwin":
                subprocess.Popen(["osascript", "-e", f"set volume output volume {percent}"])
            elif SYSTEM == "Linux":
                subprocess.Popen(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{percent}%"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            print(f"[Volume] could not set volume: {e}")

    def toggle_mute(self):
        try:
            if SYSTEM == "Windows" and self._endpoint is not None:
                self._endpoint.SetMute(0 if self._endpoint.GetMute() else 1, None)
            else:
                Actions.press("volumemute")
        except Exception as e:
            print(f"[Volume] could not toggle mute: {e}")


# ---------------------------------------------------------------------- #
# Brightness
# ---------------------------------------------------------------------- #
class BrightnessController:
    """Screen brightness in percent using `screen_brightness_control`."""

    def __init__(self):
        self._last_set = None
        self._last_time = 0.0
        try:
            import screen_brightness_control as sbc
            self._sbc = sbc
            self.available = True
        except Exception as e:
            print(f"[Brightness] screen_brightness_control not available: {e}")
            self._sbc = None
            self.available = False

    def get(self):
        if self._sbc:
            try:
                value = self._sbc.get_brightness()
                return int(value[0] if isinstance(value, list) else value)
            except Exception:
                pass
        return self._last_set if self._last_set is not None else 50

    def set(self, percent, min_interval=0.15):
        """Brightness changes are slow on most monitors, so throttle harder."""
        percent = int(max(0, min(100, percent)))
        now = time.time()
        if not self._sbc or percent == self._last_set or now - self._last_time < min_interval:
            return
        self._last_set, self._last_time = percent, now
        try:
            self._sbc.set_brightness(percent)
        except Exception as e:
            print(f"[Brightness] could not set brightness: {e}")


# ---------------------------------------------------------------------- #
# Mouse / keyboard actions (pyautogui)
# ---------------------------------------------------------------------- #
class Actions:
    """Thin wrapper around pyautogui (imported lazily)."""

    _pag = None
    MOD = "command" if SYSTEM == "Darwin" else "ctrl"  # Cmd on macOS, Ctrl elsewhere

    @classmethod
    def pag(cls):
        if cls._pag is None:
            import pyautogui
            pyautogui.PAUSE = 0          # no artificial delay between calls
            pyautogui.FAILSAFE = True    # slam mouse into a corner to abort
            cls._pag = pyautogui
        return cls._pag

    @classmethod
    def screen_size(cls):
        return cls.pag().size()

    @classmethod
    def move_mouse(cls, x, y):
        w, h = cls.screen_size()
        # Keep 1px away from the corners so pyautogui's fail-safe isn't triggered.
        x = max(1, min(w - 2, int(x)))
        y = max(1, min(h - 2, int(y)))
        cls.pag().moveTo(x, y)

    @classmethod
    def click(cls, button="left", clicks=1):
        cls.pag().click(button=button, clicks=clicks)

    @classmethod
    def mouse_down(cls):
        cls.pag().mouseDown()

    @classmethod
    def mouse_up(cls):
        cls.pag().mouseUp()

    @classmethod
    def scroll(cls, notches):
        """Positive = up, negative = down. One notch = one wheel click."""
        # On Windows pyautogui sends raw wheel deltas (120 = one notch).
        factor = 120 if SYSTEM == "Windows" else 1
        cls.pag().scroll(int(notches * factor))

    @classmethod
    def press(cls, key):
        cls.pag().press(key)

    @classmethod
    def hotkey(cls, *keys):
        cls.pag().hotkey(*keys)

    # ---- higher level shortcuts ------------------------------------- #
    @classmethod
    def next_tab(cls):
        cls.hotkey("ctrl", "tab")  # works in browsers / editors on every OS

    @classmethod
    def prev_tab(cls):
        cls.hotkey("ctrl", "shift", "tab")

    @classmethod
    def switch_window(cls):
        if SYSTEM == "Darwin":
            cls.hotkey("command", "tab")
        else:
            cls.hotkey("alt", "tab")

    @classmethod
    def show_desktop(cls):
        if SYSTEM == "Windows":
            cls.hotkey("win", "d")
        elif SYSTEM == "Darwin":
            cls.press("f11")
        else:
            cls.hotkey("ctrl", "alt", "d")

    @classmethod
    def play_pause(cls):
        cls.press("playpause")

    @classmethod
    def screenshot(cls, folder="screenshots"):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, datetime.now().strftime("screenshot_%Y%m%d_%H%M%S.png"))
        cls.pag().screenshot(path)
        return path
