"""Frame sources. Every source returns HxWx3 RGB uint8 frames from ``grab()``.

MssSource       real screen capture via mss (needs Screen Recording permission on macOS)
SyntheticSource generated frames for tests and demos (no permission needed)

A ScreenCaptureKit source would implement the same two methods.
"""

from __future__ import annotations

import colorsys
import time
from typing import Protocol

import numpy as np


class FrameSource(Protocol):
    def grab(self) -> np.ndarray: ...
    def close(self) -> None: ...


class MssSource:
    def __init__(self, monitor: int = 1):
        import mss  # imported lazily so tests and the sim never need it

        self._mss = mss.mss()
        mons = self._mss.monitors
        if not 0 <= monitor < len(mons):
            self._mss.close()
            raise ValueError(f"monitor {monitor} not found; available: 0 (all) .. {len(mons) - 1}")
        self.monitor = mons[monitor]

    def grab(self) -> np.ndarray:
        shot = self._mss.grab(self.monitor)
        bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return bgra[:, :, 2::-1]  # BGRA -> RGB view, no copy

    def close(self) -> None:
        self._mss.close()


class SyntheticSource:
    """Generated frames.

    mode="rainbow": a hue wheel around the screen edges that rotates over time.
    mode="edges":   static red top, green right, blue bottom, white left.
    mode="solid":   one colour everywhere (``color``).
    """

    def __init__(self, mode: str = "rainbow", width: int = 320, height: int = 180,
                 period_s: float = 6.0, color: tuple[int, int, int] = (255, 0, 0),
                 clock=time.monotonic):
        if mode not in ("rainbow", "edges", "solid"):
            raise ValueError(f"unknown synthetic mode {mode!r}")
        self.mode = mode
        self.w, self.h = width, height
        self.period_s = period_s
        self.color = color
        self.clock = clock
        self._t0 = clock()
        ys, xs = np.mgrid[0:height, 0:width]
        # angle of each pixel around the centre, 0..1
        self._angle = (np.arctan2(ys - height / 2, xs - width / 2) / (2 * np.pi)) % 1.0
        self._lut = np.array([colorsys.hsv_to_rgb(i / 256, 1.0, 1.0) for i in range(256)]) * 255

    def grab(self) -> np.ndarray:
        if self.mode == "solid":
            return np.full((self.h, self.w, 3), self.color, dtype=np.uint8)
        if self.mode == "edges":
            return edges_frame(self.w, self.h)
        phase = ((self.clock() - self._t0) / self.period_s) % 1.0
        idx = (((self._angle + phase) % 1.0) * 255).astype(np.intp)
        return self._lut[idx].astype(np.uint8)

    def close(self) -> None:
        pass


def edges_frame(w: int = 320, h: int = 180, band: float = 0.15) -> np.ndarray:
    """Red top, green right, blue bottom, white left; corners belong to left/right."""
    f = np.zeros((h, w, 3), dtype=np.uint8)
    by, bx = int(h * band), int(w * band)
    f[:by] = (255, 0, 0)
    f[h - by:] = (0, 0, 255)
    f[:, w - bx:] = (0, 255, 0)
    f[:, :bx] = (255, 255, 255)
    return f


def frame_health(frame: np.ndarray) -> tuple[bool, str]:
    """Sanity check for a captured frame.

    A uniformly grey or black frame from a running desktop almost always means
    the Screen Recording permission is missing or the capture API is broken.
    """
    step = max(1, frame.shape[1] // 160)
    small = frame[::step, ::step, :3].astype(np.float64)
    mean = small.reshape(-1, 3).mean(axis=0)
    spread = float(small.std())
    rgb = "rgb(" + ", ".join(f"{v:.0f}" for v in mean) + ")"
    if spread < 3.0:
        kind = "black" if mean.max() < 8 else "uniform grey" if np.ptp(mean) < 6 else "uniform"
        return False, (
            f"frame is {kind} (mean {rgb}, spread {spread:.1f}). Likely causes: "
            "(1) Screen Recording permission not granted to this terminal, or "
            "(2) the macOS capture path mss uses is not returning real pixels on this macOS. "
            "A truly single-colour screen also triggers this."
        )
    return True, f"capture OK (mean {rgb}, spread {spread:.1f}, {frame.shape[1]}x{frame.shape[0]})"
