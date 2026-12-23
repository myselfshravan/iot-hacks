import numpy as np
import pytest

from ambisync.protocol import DNRGB, DRGB, encode
from ambisync.sim import Simulator, parse_packet, power_limit


def rand_colors(n, seed=0):
    return np.random.default_rng(seed).integers(0, 256, size=(n, 3), dtype=np.uint8)


def test_drgb_for_small_strips():
    c = rand_colors(112)
    pkts = encode(c, timeout=2)
    assert len(pkts) == 1
    assert pkts[0][0] == DRGB and pkts[0][1] == 2
    assert len(pkts[0]) == 2 + 112 * 3
    assert pkts[0][2:5] == bytes(c[0])


def test_drgb_at_limit_dnrgb_above():
    assert encode(rand_colors(490))[0][0] == DRGB
    pkts = encode(rand_colors(491))
    assert [p[0] for p in pkts] == [DNRGB, DNRGB]


def test_dnrgb_chunking_and_start_index():
    c = rand_colors(1200)
    pkts = encode(c)
    assert len(pkts) == 3  # 489 + 489 + 222
    starts = [(p[2] << 8) | p[3] for p in pkts]
    assert starts == [0, 489, 978]
    assert [(len(p) - 4) // 3 for p in pkts] == [489, 489, 222]
    assert all(len(p) <= 1472 for p in pkts)  # fits one Ethernet-MTU datagram


@pytest.mark.parametrize("n", [1, 112, 490, 491, 1200])
def test_round_trip_through_sim_parser(n):
    c = rand_colors(n, seed=n)
    leds = [None] * n
    for pkt in encode(c, timeout=2):
        parsed = parse_packet(pkt, n)
        assert parsed is not None
        timeout, updates = parsed
        assert timeout == 2
        for i, rgb in updates:
            leds[i] = rgb
    assert leds == [tuple(int(v) for v in row) for row in c]


def test_warls_accepted():
    timeout, updates = parse_packet(bytes([1, 5, 3, 10, 20, 30, 0, 1, 2, 3]), 10)
    assert timeout == 5
    assert updates == [(3, (10, 20, 30)), (0, (1, 2, 3))]


def test_extra_leds_ignored():
    _, updates = parse_packet(encode(rand_colors(20))[0], 8)
    assert len(updates) == 8


@pytest.mark.parametrize("pkt", [
    b"", b"\x02", bytes([2, 2]),            # empty
    bytes([2, 2, 1, 2]),                     # not a multiple of 3
    bytes([4, 2, 0]),                        # DNRGB header cut short
    bytes([4, 2, 0, 0, 1]),                  # DNRGB partial triplet
    bytes([1, 2, 0, 1, 2]),                  # WARLS partial
    bytes([9, 2, 1, 2, 3]),                  # unknown protocol
    bytes([2, 2]) + bytes(3 * 491),          # too many for DRGB
])
def test_malformed_rejected(pkt):
    assert parse_packet(pkt, 112) is None
    sim = Simulator(112)
    assert sim.handle(pkt, now=0.0) is False
    assert sim.dropped == 1 and sim.packets == 0


def test_bad_input_to_encoder():
    with pytest.raises(ValueError):
        encode(np.zeros((4, 4), dtype=np.uint8))
    with pytest.raises(ValueError):
        encode(np.zeros((4, 3), dtype=np.uint8), timeout=300)


def test_sim_timeout_fades_to_black():
    sim = Simulator(4)
    pkt = encode(np.full((4, 3), 100, dtype=np.uint8), timeout=2)[0]
    sim.handle(pkt, now=10.0)
    assert sim.frame(now=11.0) == [(100, 100, 100)] * 4
    assert sim.frame(now=12.0) == [(100, 100, 100)] * 4  # exactly at timeout
    mid = sim.frame(now=12.25)[0][0]
    assert 0 < mid < 100                                    # fading
    assert sim.frame(now=12.6) == [(0, 0, 0)] * 4           # black after FADE_S


def test_sim_timeout_255_never_expires():
    sim = Simulator(2)
    sim.handle(bytes([2, 255, 9, 9, 9, 9, 9, 9]), now=0.0)
    assert sim.frame(now=1e6) == [(9, 9, 9)] * 2


def test_sim_dark_before_first_packet():
    assert Simulator(3).frame(now=0.0) == [(0, 0, 0)] * 3


def test_sim_power_limit():
    leds = [(255, 255, 255)] * 112  # 6720 mA
    out, ma = power_limit(leds, 3000)
    assert ma == pytest.approx(6720)
    assert sum(sum(p) for p in out) / 255 * 20 <= 3000


def test_sim_ring_has_one_cell_per_led():
    from ambisync.layout import Layout
    from ambisync.sim import render, ring_cells

    for lay in (Layout(), Layout(top=12, right=7, bottom=12, left=7, bottom_gap=4,
                                 start="top-right", direction="ccw")):
        cols, rows, cells = ring_cells(lay, max_cols=200)
        assert len(set(cells)) == lay.count
        assert all(0 <= c < cols and 0 <= r < rows for c, r in cells)
        text = render([(255, 0, 0)] * lay.count, cols, rows, cells, color=True)
        assert text.count("38;2;255;0;0m") == lay.count
