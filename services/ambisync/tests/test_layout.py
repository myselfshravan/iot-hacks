"""Zone-mapping tests: LED index -> screen region."""

import itertools

import pytest

from ambisync.layout import CORNERS, Layout


def corner_of(zone):
    """Which screen corner a zone touches most closely."""
    cx, cy = zone.center
    return ("top" if cy < 0.5 else "bottom") + "-" + ("left" if cx < 0.5 else "right")


def test_total_is_sum_of_edges():
    lay = Layout(top=10, right=5, bottom=10, left=5)
    assert lay.count == 30
    assert len(lay.zones()) == 30


def test_default_layout_is_112():
    assert Layout().count == 112


@pytest.mark.parametrize("start,direction", list(itertools.product(CORNERS, ("cw", "ccw"))))
def test_start_corner_and_direction(start, direction):
    lay = Layout(top=8, right=4, bottom=8, left=4, start=start, direction=direction)
    z = lay.zones()
    # LED 0 sits at the start corner; so does the last LED (the strip closes the loop)
    assert corner_of(z[0]) == start
    assert corner_of(z[-1]) == start
    # the first edge walked is the one implied by corner + direction
    first_edge = {
        ("top-left", "cw"): "top", ("top-right", "cw"): "right",
        ("bottom-right", "cw"): "bottom", ("bottom-left", "cw"): "left",
        ("top-left", "ccw"): "left", ("bottom-left", "ccw"): "bottom",
        ("bottom-right", "ccw"): "right", ("top-right", "ccw"): "top",
    }[(start, direction)]
    assert z[0].edge == first_edge


def test_cw_from_bottom_left_walks_up_the_left_edge():
    z = Layout(top=8, right=4, bottom=8, left=4, start="bottom-left", direction="cw").zones()
    left = z[:4]
    assert all(q.edge == "left" for q in left)
    ys = [q.center[1] for q in left]
    assert ys == sorted(ys, reverse=True)  # moving up = decreasing y
    top = z[4:12]
    xs = [q.center[0] for q in top]
    assert all(q.edge == "top" for q in top) and xs == sorted(xs)


def test_ccw_is_cw_reversed():
    cw = Layout(top=6, right=3, bottom=6, left=3, start="top-left", direction="cw").zones()
    ccw = Layout(top=6, right=3, bottom=6, left=3, start="top-left", direction="ccw").zones()
    assert ccw == list(reversed(cw))


def test_adjacent_leds_are_neighbours():
    """Walking the strip never jumps across the screen."""
    for start, direction in itertools.product(CORNERS, ("cw", "ccw")):
        z = Layout(top=16, right=9, bottom=16, left=9, start=start, direction=direction).zones()
        for a, b in zip(z, z[1:]):
            dx = abs(a.center[0] - b.center[0])
            dy = abs(a.center[1] - b.center[1])
            assert dx + dy < 0.25, (start, direction, a, b)


def test_offset_rotates_indices():
    base = Layout(top=8, right=4, bottom=8, left=4).zones()
    shifted = Layout(top=8, right=4, bottom=8, left=4, offset=3).zones()
    assert shifted == base[3:] + base[:3]
    neg = Layout(top=8, right=4, bottom=8, left=4, offset=-2).zones()
    assert neg == base[-2:] + base[:-2]


def test_bottom_gap_removes_middle_leds():
    lay = Layout(top=10, right=5, bottom=10, left=5, bottom_gap=4)
    assert lay.count == 26
    bottom = [q for q in lay.zones() if q.edge == "bottom"]
    assert len(bottom) == 6
    xs = sorted(q.center[0] for q in bottom)
    # nothing in the middle 40% (behind the stand), 3 LEDs either side
    assert not any(0.3 < x < 0.7 for x in xs)
    assert sum(x < 0.5 for x in xs) == 3


def test_odd_bottom_gap():
    lay = Layout(top=10, right=5, bottom=11, left=5, bottom_gap=3)
    assert len([q for q in lay.zones() if q.edge == "bottom"]) == 8


def test_zones_in_bounds_and_edges_do_not_overlap():
    lay = Layout(top=12, right=7, bottom=12, left=7, depth=0.1)
    zones = lay.zones()
    for q in zones:
        x0, y0, x1, y1 = q.rect
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    for edge in ("top", "right", "bottom", "left"):
        rects = [q.rect for q in zones if q.edge == edge]
        for a, b in itertools.combinations(rects, 2):
            overlap_x = min(a[2], b[2]) - max(a[0], b[0])
            overlap_y = min(a[3], b[3]) - max(a[1], b[1])
            assert overlap_x <= 1e-9 or overlap_y <= 1e-9, (edge, a, b)


def test_edge_bands_have_configured_depth():
    for q in Layout(depth=0.08).zones():
        x0, y0, x1, y1 = q.rect
        thick = (y1 - y0) if q.edge in ("top", "bottom") else (x1 - x0)
        assert thick == pytest.approx(0.08)


def test_empty_edge_allowed():
    # strip on three sides only (no bottom)
    lay = Layout(top=10, right=5, bottom=0, left=5, start="bottom-left", direction="cw")
    z = lay.zones()
    assert lay.count == 20 and z[0].edge == "left"
    ccw = Layout(top=10, right=5, bottom=0, left=5, start="bottom-right", direction="ccw").zones()
    assert ccw[0].edge == "right"


@pytest.mark.parametrize("kwargs", [
    dict(start="middle"), dict(direction="up"), dict(bottom_gap=50),
    dict(top=-1), dict(depth=0), dict(top=0, right=0, bottom=0, left=0),
])
def test_invalid_layouts_rejected(kwargs):
    with pytest.raises(ValueError):
        Layout(**kwargs)
