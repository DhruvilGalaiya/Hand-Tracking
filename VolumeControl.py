"""
VolumeControl.py  (main file of the original project)
-----------------------------------------------------
Control your system volume by pinching your THUMB and INDEX finger.

    fingers far apart  -> volume up (max 100 %)
    fingers together   -> volume down (min 0 %)

Run:    python VolumeControl.py
Quit:   press 'q' in the video window

Needs HandTrackingModule.py and SystemControls.py in the same folder.
"""

import time

import cv2
import numpy as np

import HandTrackingModule as htm
from SystemControls import VolumeController

# ---------------- Settings ---------------- #
wCam, hCam = 1280, 720
# Pinch length is divided by the hand size, so these ratios work whether
# your hand is close to or far from the camera.
MIN_RATIO, MAX_RATIO = 0.25, 1.6
SMOOTHNESS = 5  # volume snaps to multiples of this (%)
# ------------------------------------------ #


def main():
    cap = cv2.VideoCapture(0)
    cap.set(3, wCam)
    cap.set(4, hCam)

    detector = htm.handDetector(detectionCon=0.7, maxHands=1)
    volume = VolumeController()

    volPer = volume.get()
    volBar = np.interp(volPer, [0, 100], [400, 150])
    pTime = 0

    while True:
        success, img = cap.read()
        if not success:
            print("Could not read from the webcam.")
            break
        img = cv2.flip(img, 1)  # mirror view feels natural

        img = detector.findHands(img)
        lmList, bbox = detector.findPosition(img, draw=False)

        if lmList:
            # Distance between thumb tip (4) and index tip (8)
            length, img, info = detector.findDistance(4, 8, img)
            ratio = length / max(detector.handSize(), 1)

            # Map the pinch to a volume percentage
            volPer = np.interp(ratio, [MIN_RATIO, MAX_RATIO], [0, 100])
            volPer = SMOOTHNESS * round(volPer / SMOOTHNESS)
            volBar = np.interp(volPer, [0, 100], [400, 150])

            volume.set(volPer)

            # Green dot when fingers touch (= minimum volume)
            if ratio < MIN_RATIO:
                cv2.circle(img, (info[4], info[5]), 12, (0, 255, 0), cv2.FILLED)

        # ---- Volume bar ---- #
        cv2.rectangle(img, (50, 150), (85, 400), (255, 0, 0), 3)
        cv2.rectangle(img, (50, int(volBar)), (85, 400), (255, 0, 0), cv2.FILLED)
        cv2.putText(img, f"{int(volPer)} %", (40, 450),
                    cv2.FONT_HERSHEY_COMPLEX, 1, (255, 0, 0), 3)

        # ---- FPS ---- #
        cTime = time.time()
        fps = 1 / (cTime - pTime) if pTime else 0
        pTime = cTime
        cv2.putText(img, f"FPS: {int(fps)}", (40, 50),
                    cv2.FONT_HERSHEY_COMPLEX, 1, (255, 0, 0), 3)

        cv2.imshow("Volume Control", img)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
