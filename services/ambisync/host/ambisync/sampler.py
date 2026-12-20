"""Frame -> per-LED mean colours.

The frame is stride-downsampled to about ``sample_width`` pixels wide, then
every zone's mean is read from a summed-area table, so the cost per frame is
one cumsum plus O(zones) lookups regardless of zone size.
"""

from __future__ import annotations

import numpy as np

from .layout import Layout


class EdgeSampler:
    def __init__(self, layout: Layout, sample_width: int = 160, leds_per_zone: int = 1):
        if leds_per_zone < 1:
            raise ValueError("leds_per_zone must be >= 1")
        self.layout = layout
        self.sample_width = max(8, int(sample_width))
        self.leds_per_zone = leds_per_zone
        self._zones = layout.zones()
        self._shape: tuple[int, int] | None = None
        self._stride = 1
        self._idx: tuple[np.ndarray, ...] | None = None
        self._area: np.ndarray | None = None

    @property
    def count(self) -> int:
        return len(self._zones)

    def _prepare(self, h: int, w: int) -> None:
        stride = max(1, w // self.sample_width)
        sh, sw = -(-h // stride), -(-w // stride)  # ceil: size of frame[::stride, ::stride]
        x0 = np.empty(self.count, dtype=np.intp)
        x1 = np.empty_like(x0)
        y0 = np.empty_like(x0)
        y1 = np.empty_like(x0)
        for i, z in enumerate(self._zones):
            a, b, c, d = z.rect
            x0[i], x1[i] = _span(a, c, sw)
            y0[i], y1[i] = _span(b, d, sh)
        self._shape = (h, w)
        self._stride = stride
        self._idx = (y0, x0, y1, x1)
        self._area = ((y1 - y0) * (x1 - x0)).astype(np.float64)[:, None]

    def sample(self, frame: np.ndarray) -> np.ndarray:
        """frame: HxWx3 RGB uint8 -> (count, 3) float64 sRGB means in 0..255."""
        if frame.ndim != 3 or frame.shape[2] < 3:
            raise ValueError(f"expected HxWx3 frame, got shape {frame.shape}")
        h, w = frame.shape[:2]
        if self._shape != (h, w):
            self._prepare(h, w)
        s = self._stride
        small = frame[::s, ::s, :3]
        sat = np.zeros((small.shape[0] + 1, small.shape[1] + 1, 3), dtype=np.int64)
        np.cumsum(np.cumsum(small, axis=0, dtype=np.int64), axis=1, out=sat[1:, 1:])
        y0, x0, y1, x1 = self._idx
        sums = sat[y1, x1] - sat[y0, x1] - sat[y1, x0] + sat[y0, x0]
        colors = sums / self._area
        k = self.leds_per_zone
        if k > 1:
            colors = _group_mean(colors, k)
        return colors


def _span(lo: float, hi: float, size: int) -> tuple[int, int]:
    a = int(round(lo * size))
    b = int(round(hi * size))
    a = min(max(a, 0), size - 1)
    b = min(max(b, a + 1), size)
    return a, b


def _group_mean(colors: np.ndarray, k: int) -> np.ndarray:
    """Average each run of k consecutive LEDs and give every LED its group's colour."""
    n = len(colors)
    out = np.empty_like(colors)
    for g in range(0, n, k):
        out[g:g + k] = colors[g:g + k].mean(axis=0)
    return out
