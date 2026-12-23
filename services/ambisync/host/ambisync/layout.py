"""Strip layout -> ordered zone rectangles.

Every LED index maps to one rectangle in normalised screen coordinates
(x0, y0, x1, y1), with (0, 0) at the top-left and (1, 1) at the bottom-right.
The rectangle is a band ``depth`` deep along the edge the LED sits on.

Geometry is built clockwise from the top-left corner, then rotated/reversed
so index 0 is the first LED after ``start`` going in ``direction``, then
shifted by ``offset`` for strips whose first LED is not at a corner.
"""

from __future__ import annotations

from dataclasses import dataclass

CORNERS = ("top-left", "top-right", "bottom-right", "bottom-left")
DIRECTIONS = ("cw", "ccw")

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class Zone:
    edge: str  # "top" | "right" | "bottom" | "left"
    rect: Rect

    @property
    def center(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.rect
        return ((x0 + x1) / 2, (y0 + y1) / 2)


@dataclass(frozen=True)
class Layout:
    top: int = 36
    right: int = 20
    bottom: int = 36
    left: int = 20
    start: str = "bottom-left"
    direction: str = "cw"
    offset: int = 0
    bottom_gap: int = 0  # LED slots removed from the middle of the bottom edge (monitor stand)
    depth: float = 0.08  # edge band depth, fraction of screen width/height

    def __post_init__(self) -> None:
        for name in ("top", "right", "bottom", "left"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")
        if self.start not in CORNERS:
            raise ValueError(f"start must be one of {CORNERS}, got {self.start!r}")
        if self.direction not in DIRECTIONS:
            raise ValueError(f"direction must be one of {DIRECTIONS}, got {self.direction!r}")
        if not 0 <= self.bottom_gap <= self.bottom:
            raise ValueError("bottom_gap must be between 0 and bottom")
        if not 0 < self.depth <= 0.5:
            raise ValueError("depth must be in (0, 0.5]")
        if self.count == 0:
            raise ValueError("layout has no LEDs")

    @property
    def count(self) -> int:
        return self.top + self.right + self.bottom - self.bottom_gap + self.left

    def zones(self) -> list[Zone]:
        """Zones in strip order: element i is the screen region for LED i."""
        geo, edge_starts_cw = self._clockwise_from_top_left()
        n = len(geo)
        if self.direction == "cw":
            first_edge = {"top-left": "top", "top-right": "right",
                          "bottom-right": "bottom", "bottom-left": "left"}[self.start]
            seq = geo
            start_idx = edge_starts_cw[first_edge]
        else:
            # Reversing the clockwise list gives a ccw walk that starts at the top-left
            # corner and runs down the left edge.
            seq = list(reversed(geo))
            # In reversed order, an edge's ccw-first LED is its cw-last LED.
            ends = _edge_ends_cw(edge_starts_cw, n, self)
            first_edge = {"top-left": "left", "bottom-left": "bottom",
                          "bottom-right": "right", "top-right": "top"}[self.start]
            start_idx = (n - 1 - ends[first_edge]) % n
        start_idx = (start_idx + self.offset) % n
        return seq[start_idx:] + seq[:start_idx]

    def _clockwise_from_top_left(self) -> tuple[list[Zone], dict[str, int]]:
        d = self.depth
        geo: list[Zone] = []
        starts: dict[str, int] = {}

        starts["top"] = len(geo)
        for j in range(self.top):
            geo.append(Zone("top", (j / self.top, 0.0, (j + 1) / self.top, d)))

        starts["right"] = len(geo)
        for j in range(self.right):
            geo.append(Zone("right", (1.0 - d, j / self.right, 1.0, (j + 1) / self.right)))

        starts["bottom"] = len(geo)
        b = self.bottom
        if b:
            kept = b - self.bottom_gap
            right_half = kept - kept // 2  # LEDs before the gap (bottom runs right -> left)
            slots = list(range(right_half)) + list(range(right_half + self.bottom_gap, b))
            for j in slots:
                geo.append(Zone("bottom", (1.0 - (j + 1) / b, 1.0 - d, 1.0 - j / b, 1.0)))

        starts["left"] = len(geo)
        for j in range(self.left):
            geo.append(Zone("left", (0.0, 1.0 - (j + 1) / self.left, d, 1.0 - j / self.left)))

        return geo, starts


def _edge_ends_cw(starts: dict[str, int], n: int, layout: Layout) -> dict[str, int]:
    """Index of the last LED of each edge in clockwise order (wraps for empty edges)."""
    counts = {"top": layout.top, "right": layout.right,
              "bottom": layout.bottom - layout.bottom_gap, "left": layout.left}
    return {e: (starts[e] + counts[e] - 1) % n for e in counts}
