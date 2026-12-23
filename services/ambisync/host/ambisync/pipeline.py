"""Colour pipeline: EMA smoothing -> brightness -> gamma -> current limiter -> uint8.

The limiter runs last on the post-gamma values, because those are what the
LEDs actually draw (WS2812B PWM is linear in duty cycle).
"""

from __future__ import annotations

import math

import numpy as np

# Adafruit worst case: 60 mA per LED at full white, i.e. 20 mA per channel at 255.
MA_PER_CHANNEL = 20.0


def estimate_milliamps(colors: np.ndarray, ma_per_channel: float = MA_PER_CHANNEL) -> float:
    """Estimated strip current for uint8 (or 0..255 float) RGB values."""
    return float(np.asarray(colors, dtype=np.float64).sum() / 255.0 * ma_per_channel)


class ColorPipeline:
    def __init__(
        self,
        smoothing: float = 0.12,
        max_brightness: float = 0.8,
        gamma: float = 2.2,
        max_milliamps: float = 2500.0,
        ma_per_channel: float = MA_PER_CHANNEL,
    ):
        if smoothing < 0:
            raise ValueError("smoothing must be >= 0")
        if not 0.0 <= max_brightness <= 1.0:
            raise ValueError("max_brightness must be in [0, 1]")
        if gamma <= 0:
            raise ValueError("gamma must be > 0")
        if max_milliamps <= 0:
            raise ValueError("max_milliamps must be > 0")
        self.tau = smoothing
        self.max_brightness = max_brightness
        self.gamma = gamma
        self.max_milliamps = max_milliamps
        self.ma_per_channel = ma_per_channel
        self._state: np.ndarray | None = None
        self._last_t: float | None = None

    def reset(self) -> None:
        self._state = None
        self._last_t = None

    def smooth(self, colors: np.ndarray, now: float) -> np.ndarray:
        """Time-based EMA: alpha = 1 - exp(-dt / tau). tau = 0 disables smoothing."""
        colors = np.asarray(colors, dtype=np.float64)
        if self._state is None or self._state.shape != colors.shape or self.tau == 0:
            self._state = colors.copy()
        else:
            dt = max(0.0, now - (self._last_t if self._last_t is not None else now))
            alpha = 1.0 - math.exp(-dt / self.tau)
            self._state += alpha * (colors - self._state)
        self._last_t = now
        return self._state.copy()

    def shape(self, colors: np.ndarray) -> np.ndarray:
        """Brightness, gamma and current limit on smoothed sRGB 0..255 -> uint8."""
        c = np.clip(np.asarray(colors, dtype=np.float64), 0.0, 255.0) / 255.0
        c = c * self.max_brightness
        c = np.power(c, self.gamma) * 255.0
        ma = estimate_milliamps(c, self.ma_per_channel)
        if ma > self.max_milliamps:
            c *= self.max_milliamps / ma
        # floor (not round) so quantisation can never push the draw over budget
        return np.floor(c + 1e-9).astype(np.uint8)

    def process(self, colors: np.ndarray, now: float) -> np.ndarray:
        return self.shape(self.smooth(colors, now))
