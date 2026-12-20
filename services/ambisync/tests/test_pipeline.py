import math

import numpy as np
import pytest

from ambisync.pipeline import ColorPipeline, estimate_milliamps


def ones(n, v):
    return np.full((n, 3), float(v))


def test_ema_first_frame_passes_through_then_converges():
    p = ColorPipeline(smoothing=0.1)
    np.testing.assert_allclose(p.smooth(ones(4, 0), 0.0), 0)
    out = p.smooth(ones(4, 255), 0.1)  # one tau later
    np.testing.assert_allclose(out, 255 * (1 - math.exp(-1)))
    for k in range(2, 30):
        out = p.smooth(ones(4, 255), 0.1 * k)
    np.testing.assert_allclose(out, 255, atol=1e-6)


def test_ema_is_frame_rate_independent():
    """Same elapsed time gives the same result at 30 fps and 120 fps."""
    a, b = ColorPipeline(smoothing=0.12), ColorPipeline(smoothing=0.12)
    a.smooth(ones(1, 0), 0.0)
    b.smooth(ones(1, 0), 0.0)
    for i in range(1, 31):
        ra = a.smooth(ones(1, 255), i / 30)
    for i in range(1, 121):
        rb = b.smooth(ones(1, 255), i / 120)
    np.testing.assert_allclose(ra, rb)


def test_smoothing_zero_disables():
    p = ColorPipeline(smoothing=0)
    p.smooth(ones(2, 0), 0.0)
    np.testing.assert_allclose(p.smooth(ones(2, 200), 0.001), 200)


def test_brightness_and_gamma():
    p = ColorPipeline(max_brightness=0.5, gamma=2.0, max_milliamps=1e9)
    out = p.shape(ones(1, 255))
    assert out.dtype == np.uint8
    assert out[0, 0] == math.floor(255 * 0.25)
    p2 = ColorPipeline(max_brightness=1.0, gamma=2.2, max_milliamps=1e9)
    assert p2.shape(ones(1, 255))[0, 0] == 255
    assert p2.shape(ones(1, 0))[0, 0] == 0
    # mid grey is darkened by gamma
    assert p2.shape(ones(1, 128))[0, 0] == math.floor((128 / 255) ** 2.2 * 255 + 1e-9)


@pytest.mark.parametrize("budget", [100, 500, 1500, 2500, 6000])
def test_limiter_never_exceeds_budget(budget):
    rng = np.random.default_rng(budget)
    p = ColorPipeline(max_brightness=1.0, gamma=1.0, max_milliamps=budget)
    for _ in range(50):
        colors = rng.uniform(0, 255, size=(112, 3))
        out = p.shape(colors)
        assert estimate_milliamps(out) <= budget + 1e-9
    white = p.shape(ones(112, 255))
    assert estimate_milliamps(white) <= budget
    # full white at 112 LEDs is 6720 mA; under a smaller budget the limiter uses all of it,
    # minus at most one quantisation step per channel (floor)
    if budget < 6720:
        one_step_all_channels = 112 * 3 * 20 / 255
        assert estimate_milliamps(white) > budget - one_step_all_channels


def test_limiter_leaves_dim_frames_alone():
    p = ColorPipeline(max_brightness=1.0, gamma=1.0, max_milliamps=2500)
    out = p.shape(ones(10, 100))
    np.testing.assert_array_equal(out, 100)


def test_estimate_matches_60ma_per_white_led():
    assert estimate_milliamps(np.full((10, 3), 255, dtype=np.uint8)) == pytest.approx(600)


@pytest.mark.parametrize("kw", [dict(smoothing=-1), dict(max_brightness=1.5),
                                dict(gamma=0), dict(max_milliamps=0)])
def test_invalid_settings(kw):
    with pytest.raises(ValueError):
        ColorPipeline(**kw)
