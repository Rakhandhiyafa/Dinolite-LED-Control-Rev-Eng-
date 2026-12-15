"""Proof that the LED command works: stream the Dino-Lite with OpenCV and measure the picture's mean brightness with
the LEDs off, on, and off again. Restores the LED state it found. No frames are saved.

    pip install opencv-python numpy
    python tools/brightness_check.py            (from the folder above tools/)

Point the microscope at something (a table, skin) a few millimetres to a few centimetres away; in a closed cap the
difference is largest. Expected on a Dino-Lite Premier: about 1 with the LEDs off, 15 to 40 with them on.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from dinolite_led import DinoLite, DinoLiteError  # noqa: E402


def brightness(capture, frames: int = 8) -> float:
    values = []
    for _ in range(frames):
        ok, frame = capture.read()
        if ok:
            values.append(float(frame.mean()))
    if not values:
        raise RuntimeError("No frames from the camera.")
    return float(np.mean(values))


def main() -> int:
    try:
        scope = DinoLite()
    except DinoLiteError as exc:
        print(exc)
        return 1
    with scope:
        index = scope.camera.index  # DirectShow order = OpenCV CAP_DSHOW index
        capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not capture.isOpened():
            print(f"Could not open {scope.camera.name} (is DinoCapture or a browser using it?).")
            return 1
        try:
            print(f"{scope.camera.name}, camera index {index}, {int(capture.get(3))} x {int(capture.get(4))}")
            was_on = scope.led()
            brightness(capture, 15)  # let exposure settle
            rows = []
            for label, on in (("off", False), ("on", True), ("off again", False)):
                scope.set_led(on)
                time.sleep(0.5)
                rows.append((label, scope.led(), brightness(capture)))
            scope.set_led(was_on)
        finally:
            capture.release()
    print(f"{'step':<10} {'register':<9} brightness (0-255)")
    for label, state, value in rows:
        print(f"{label:<10} {'on' if state else 'off':<9} {value:6.1f}")
    works = rows[1][2] > 2 * max(rows[0][2], rows[2][2], 1.0)
    print("LED command works." if works else "No clear difference: check what the microscope is pointed at.")
    return 0 if works else 1


if __name__ == "__main__":
    sys.exit(main())
