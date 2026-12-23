"""Synthetic source -> host loop -> real UDP on localhost -> headless fake ESP32."""

import threading
import time

import numpy as np
import pytest

from ambisync import cli, config
from ambisync.layout import Layout
from ambisync.pipeline import ColorPipeline
from ambisync.sampler import EdgeSampler
from ambisync.sender import UdpSender
from ambisync.sim import Simulator
from ambisync.sources import SyntheticSource


@pytest.fixture
def sim():
    s = Simulator(112, port=0, bind="127.0.0.1", max_ma=1e9).start()
    yield s
    s.stop()


def wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_end_to_end_colours_arrive(sim):
    lay = Layout()
    sender = UdpSender("127.0.0.1", sim.port)
    pipeline = ColorPipeline(smoothing=0, max_brightness=1.0, gamma=1.0, max_milliamps=1e9)
    sampler = EdgeSampler(lay)
    stop = threading.Event()
    seen = []

    def on_frame(out):
        seen.append(out.copy())
        if len(seen) >= 5:
            stop.set()

    # run until 5 frames went out, then the loop blacks out the strip
    t = threading.Thread(target=cli.run_loop, args=(SyntheticSource("edges"), sampler, pipeline,
                                                   sender, 60.0, stop),
                         kwargs={"on_frame": on_frame})
    t.start()
    assert wait_for(lambda: sim.packets >= 3)
    frame = np.array(sim.frame())
    # left edge white, top red (default bottom-left cw layout)
    np.testing.assert_array_equal(frame[10], (255, 255, 255))
    np.testing.assert_array_equal(frame[38], (255, 0, 0))
    np.testing.assert_array_equal(frame[66], (0, 255, 0))
    np.testing.assert_array_equal(frame[94], (0, 0, 255))
    t.join(timeout=3)
    assert not t.is_alive()
    # blackout on exit
    assert wait_for(lambda: not np.array(sim.frame()).any())
    sender.close()


def test_fps_pacing_and_frame_limit(sim):
    lay = Layout()
    sender = UdpSender("127.0.0.1", sim.port)
    t0 = time.monotonic()
    n = cli.run_loop(SyntheticSource("rainbow"), EdgeSampler(lay), ColorPipeline(), sender,
                     fps=30.0, max_frames=15)
    elapsed = time.monotonic() - t0
    assert n == 15
    assert 0.4 < elapsed < 1.5  # ~0.5 s at 30 fps
    assert wait_for(lambda: sim.packets >= 15 + 1)  # frames + blackout
    sender.close()


def test_power_cap_end_to_end(sim):
    """Full white through the host limiter arrives under the budget."""
    sender = UdpSender("127.0.0.1", sim.port)
    pipeline = ColorPipeline(smoothing=0, max_brightness=1.0, max_milliamps=2000)
    src = SyntheticSource("solid", color=(255, 255, 255))
    sender.send(pipeline.process(EdgeSampler(Layout()).sample(src.grab()), 0.0))
    assert wait_for(lambda: sim.packets >= 1)
    sim.frame()
    assert sim.last_ma <= 2000
    sender.close()


def test_unreachable_host_is_not_fatal():
    sender = UdpSender("no-such-host.invalid", 21324)
    assert sender.addr is None
    assert sender.send(np.zeros((3, 3), dtype=np.uint8)) is False
    assert sender.errors >= 1
    sender.close()


def test_cli_run_synthetic_against_sim(sim, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no stray ambisync.toml
    rc = cli.main(["run", "--source", "synthetic", "--host", "127.0.0.1",
                   "--port", str(sim.port), "--frames", "10", "--fps", "60"])
    assert rc == 0
    assert wait_for(lambda: sim.packets >= 11)


def test_config_file_and_overrides(tmp_path):
    p = tmp_path / "ambisync.toml"
    p.write_text('[layout]\ntop = 10\nright = 5\nbottom = 10\nleft = 5\nstart = "top-left"\n'
                 '[color]\nfps = 60\nmax_brightness = 1\n[network]\nhost = "10.0.0.5"\n')
    cfg = config.load(p)
    assert cfg.build_layout().count == 30
    assert cfg.color.max_brightness == 1.0
    cfg = config.override(cfg, network__host="1.2.3.4", color__fps=None)
    assert cfg.network.host == "1.2.3.4" and cfg.color.fps == 60.0


@pytest.mark.parametrize("text", ['[nope]\na = 1\n', '[layout]\nbogus = 1\n',
                                  '[layout]\ntop = "x"\n'])
def test_bad_config_rejected(tmp_path, text):
    p = tmp_path / "c.toml"
    p.write_text(text)
    with pytest.raises(ValueError):
        config.load(p)


def test_example_config_matches_defaults():
    from pathlib import Path

    example = Path(__file__).resolve().parent.parent / "ambisync.example.toml"
    assert config.load(example) == config.Config()
