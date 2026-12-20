import numpy as np
import pytest

from ambisync.layout import Layout
from ambisync.sampler import EdgeSampler
from ambisync.sources import SyntheticSource, edges_frame

RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)


def interior(zones, edge, margin=0.2):
    """Indices of zones on ``edge`` away from the corners."""
    out = []
    for i, z in enumerate(zones):
        cx, cy = z.center
        along = cx if edge in ("top", "bottom") else cy
        if z.edge == edge and margin < along < 1 - margin:
            out.append(i)
    return out


@pytest.mark.parametrize("w,h", [(320, 180), (1920, 1080), (2560, 1440), (1512, 982)])
def test_coloured_edges_map_to_right_leds(w, h):
    lay = Layout()
    zones = lay.zones()
    colors = EdgeSampler(lay).sample(edges_frame(w, h))
    assert colors.shape == (112, 3)
    for edge, rgb in (("top", RED), ("right", GREEN), ("bottom", BLUE), ("left", WHITE)):
        idx = interior(zones, edge)
        assert idx, edge
        np.testing.assert_allclose(colors[idx], np.tile(rgb, (len(idx), 1)), atol=1)


def test_index_order_follows_layout():
    """With the default bottom-left cw layout: left (white) first, then top (red)."""
    lay = Layout()
    c = EdgeSampler(lay).sample(edges_frame(1920, 1080))
    np.testing.assert_allclose(c[10], WHITE, atol=1)   # middle of the left edge
    np.testing.assert_allclose(c[20 + 18], RED, atol=1)  # middle of the top edge
    np.testing.assert_allclose(c[56 + 10], GREEN, atol=1)
    np.testing.assert_allclose(c[76 + 18], BLUE, atol=1)


def test_solid_frame_gives_that_colour_everywhere():
    frame = SyntheticSource("solid", color=(10, 200, 30)).grab()
    c = EdgeSampler(Layout()).sample(frame)
    np.testing.assert_allclose(c, np.tile((10, 200, 30), (112, 1)))


def test_mean_is_exact_over_band():
    lay = Layout(top=1, right=0, bottom=0, left=0, depth=0.5)
    f = np.zeros((10, 10, 3), dtype=np.uint8)
    f[:5, :5] = 200  # left half of the top band
    c = EdgeSampler(lay, sample_width=10).sample(f)
    np.testing.assert_allclose(c[0], (100, 100, 100))


def test_grouping_averages_consecutive_leds():
    lay = Layout(top=4, right=0, bottom=0, left=0, start="top-left", depth=0.5)
    f = np.zeros((8, 8, 3), dtype=np.uint8)
    f[:, 0:2] = (200, 0, 0)  # LED 0 red, LED 1 black, ...
    f[:, 4:6] = (0, 100, 0)  # LED 2 green
    s1 = EdgeSampler(lay, sample_width=8).sample(f)
    s2 = EdgeSampler(lay, sample_width=8, leds_per_zone=2).sample(f)
    np.testing.assert_allclose(s1[0], (200, 0, 0))
    np.testing.assert_allclose(s2[0], (100, 0, 0))
    np.testing.assert_allclose(s2[1], (100, 0, 0))
    np.testing.assert_allclose(s2[2], (0, 50, 0))


def test_resolution_change_is_handled():
    s = EdgeSampler(Layout())
    a = s.sample(edges_frame(320, 180))
    b = s.sample(edges_frame(1280, 720))
    np.testing.assert_allclose(a[10], b[10], atol=1)


def test_bgra_view_from_mss_layout():
    """MssSource returns a reversed-channel view; the sampler must accept it."""
    bgra = np.zeros((90, 160, 4), dtype=np.uint8)
    bgra[..., 0] = 255  # blue in BGRA
    rgb_view = bgra[:, :, 2::-1]
    c = EdgeSampler(Layout()).sample(rgb_view)
    np.testing.assert_allclose(c[0], BLUE)


def test_bad_frame_rejected():
    with pytest.raises(ValueError):
        EdgeSampler(Layout()).sample(np.zeros((10, 10), dtype=np.uint8))
