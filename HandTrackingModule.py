"""
HandTrackingModule.py
---------------------
Helper module (do NOT run this directly for the main app).

Wraps MediaPipe Hands so the other scripts can simply ask:
    * "where are the hands?"            -> findHands()
    * "where is each landmark?"         -> findPosition()
    * "which fingers are up?"           -> fingersUp()
    * "how far apart are two points?"   -> findDistance()

MediaPipe hand landmark ids (21 points per hand):

    0  WRIST
    1  THUMB_CMC     2  THUMB_MCP     3  THUMB_IP      4  THUMB_TIP
    5  INDEX_MCP     6  INDEX_PIP     7  INDEX_DIP     8  INDEX_TIP
    9  MIDDLE_MCP   10  MIDDLE_PIP   11  MIDDLE_DIP   12  MIDDLE_TIP
   13  RING_MCP     14  RING_PIP     15  RING_DIP     16  RING_TIP
   17  PINKY_MCP    18  PINKY_PIP    19  PINKY_DIP    20  PINKY_TIP

Running this file on its own starts a small demo that shows the landmarks,
the finger-up pattern and the FPS, which is handy for testing your webcam.
"""

import math
import time

import cv2
import mediapipe as mp


class handDetector:
    # Landmark ids of the finger tips: thumb, index, middle, ring, pinky
    tipIds = [4, 8, 12, 16, 20]

    def __init__(self, mode=False, maxHands=1, modelComplexity=1,
                 detectionCon=0.7, trackCon=0.5):
        self.mode = mode
        self.maxHands = maxHands
        self.modelComplexity = modelComplexity
        self.detectionCon = detectionCon
        self.trackCon = trackCon

        self.mpHands = mp.solutions.hands
        self.hands = self.mpHands.Hands(
            static_image_mode=self.mode,
            max_num_hands=self.maxHands,
            model_complexity=self.modelComplexity,
            min_detection_confidence=self.detectionCon,
            min_tracking_confidence=self.trackCon,
        )
        self.mpDraw = mp.solutions.drawing_utils

        self.results = None
        self.lmList = []

    # ------------------------------------------------------------------ #
    # Detection
    # ------------------------------------------------------------------ #
    def findHands(self, img, draw=True):
        """Run MediaPipe on a BGR frame and (optionally) draw the skeleton."""
        imgRGB = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        self.results = self.hands.process(imgRGB)

        if self.results.multi_hand_landmarks and draw:
            for handLms in self.results.multi_hand_landmarks:
                self.mpDraw.draw_landmarks(img, handLms,
                                           self.mpHands.HAND_CONNECTIONS)
        return img

    def findPosition(self, img, handNo=0, draw=True):
        """
        Return (lmList, bbox) for one hand.

        lmList -> [[id, x, y], ...] in pixel coordinates (21 entries)
        bbox   -> (xmin, ymin, xmax, ymax) around the hand
        Both are empty when no hand is visible.
        """
        self.lmList = []
        bbox = ()
        if self.results and self.results.multi_hand_landmarks:
            if handNo >= len(self.results.multi_hand_landmarks):
                return self.lmList, bbox
            myHand = self.results.multi_hand_landmarks[handNo]
            h, w, _ = img.shape
            xList, yList = [], []
            for id, lm in enumerate(myHand.landmark):
                cx, cy = int(lm.x * w), int(lm.y * h)
                xList.append(cx)
                yList.append(cy)
                self.lmList.append([id, cx, cy])
                if draw:
                    cv2.circle(img, (cx, cy), 5, (255, 0, 255), cv2.FILLED)

            bbox = (min(xList), min(yList), max(xList), max(yList))
            if draw:
                cv2.rectangle(img, (bbox[0] - 20, bbox[1] - 20),
                              (bbox[2] + 20, bbox[3] + 20), (0, 255, 0), 2)
        return self.lmList, bbox

    def handType(self, handNo=0):
        """Return 'Left' / 'Right' (as seen in a mirrored selfie view) or None."""
        if self.results and self.results.multi_handedness:
            if handNo < len(self.results.multi_handedness):
                return self.results.multi_handedness[handNo].classification[0].label
        return None

    # ------------------------------------------------------------------ #
    # Gesture helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _dist(p1, p2):
        return math.hypot(p2[1] - p1[1], p2[2] - p1[2])

    def fingersUp(self):
        """
        Return a list of 5 ints [thumb, index, middle, ring, pinky],
        1 = finger extended, 0 = finger folded.

        Instead of the classic "tip.y < pip.y" test (which only works when the
        hand is perfectly upright), distances to the wrist are compared, so the
        result stays correct when the hand is tilted. The thumb is checked
        against the pinky knuckle, which works for both left and right hands.
        """
        if len(self.lmList) < 21:
            return []
        lm = self.lmList
        fingers = []

        # Thumb: extended if its tip is further from the pinky knuckle (17)
        # than its IP joint (3) is.
        fingers.append(1 if self._dist(lm[4], lm[17]) > self._dist(lm[3], lm[17]) * 1.1 else 0)

        # Other four fingers: tip further from wrist than the PIP joint.
        wrist = lm[0]
        for tip in self.tipIds[1:]:
            pip = tip - 2
            fingers.append(1 if self._dist(lm[tip], wrist) > self._dist(lm[pip], wrist) else 0)
        return fingers

    def findDistance(self, p1, p2, img=None, draw=True, r=12, t=3):
        """
        Distance in pixels between landmark p1 and p2.
        Returns (length, img, [x1, y1, x2, y2, cx, cy]).
        """
        x1, y1 = self.lmList[p1][1:]
        x2, y2 = self.lmList[p2][1:]
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2

        if img is not None and draw:
            cv2.line(img, (x1, y1), (x2, y2), (255, 0, 255), t)
            cv2.circle(img, (x1, y1), r, (255, 0, 255), cv2.FILLED)
            cv2.circle(img, (x2, y2), r, (255, 0, 255), cv2.FILLED)
            cv2.circle(img, (cx, cy), r, (0, 0, 255), cv2.FILLED)

        length = math.hypot(x2 - x1, y2 - y1)
        return length, img, [x1, y1, x2, y2, cx, cy]

    def handSize(self):
        """
        Reference length of the hand (wrist -> middle finger knuckle).
        Dividing pinch distances by this makes gestures work no matter how
        close or far the hand is from the camera.
        """
        if len(self.lmList) < 21:
            return 0
        return self._dist(self.lmList[0], self.lmList[9])


def main():
    """Quick webcam demo: shows landmarks, finger pattern and FPS."""
    pTime = 0
    cap = cv2.VideoCapture(0)
    detector = handDetector()
    while True:
        success, img = cap.read()
        if not success:
            break
        img = cv2.flip(img, 1)
        img = detector.findHands(img)
        lmList, _ = detector.findPosition(img, draw=False)
        if lmList:
            cv2.putText(img, f"Fingers: {detector.fingersUp()}  {detector.handType()}",
                        (10, 110), cv2.FONT_HERSHEY_PLAIN, 2, (0, 255, 0), 2)

        cTime = time.time()
        fps = 1 / (cTime - pTime) if pTime else 0
        pTime = cTime
        cv2.putText(img, f"FPS: {int(fps)}", (10, 60),
                    cv2.FONT_HERSHEY_PLAIN, 3, (255, 0, 255), 3)

        cv2.imshow("Hand Tracking Demo", img)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
