"""ambisync CLI: run | check-capture | test-pattern | sim."""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time

import numpy as np

from . import config as config_mod
from .pipeline import ColorPipeline, estimate_milliamps
from .sampler import EdgeSampler
from .sender import UdpSender
from .sources import FrameSource, MssSource, SyntheticSource, frame_health

log = logging.getLogger("ambisync")


def make_source(cfg: config_mod.Config, synthetic_mode: str = "rainbow") -> FrameSource:
    if cfg.capture.source == "synthetic":
        return SyntheticSource(mode=synthetic_mode)
    if cfg.capture.source == "mss":
        return MssSource(cfg.capture.monitor)
    raise ValueError(f"unknown capture source {cfg.capture.source!r}")


def run_loop(source: FrameSource, sampler: EdgeSampler, pipeline: ColorPipeline,
             sender: UdpSender, fps: float, stop: threading.Event | None = None,
             max_frames: int | None = None, check_first_frames: bool = False,
             on_frame=None) -> int:
    """Capture -> sample -> pipeline -> send at ``fps``. Returns frames sent.

    Always ends by blacking out the strip (Ctrl-C, stop event or max_frames).
    """
    stop = stop or threading.Event()
    period = 1.0 / fps
    frames = 0
    next_t = time.monotonic()
    stat_t, stat_frames = next_t, 0
    try:
        while not stop.is_set() and (max_frames is None or frames < max_frames):
            frame = source.grab()
            if check_first_frames and frames in (0, 30):
                ok, msg = frame_health(frame)
                (log.info if ok else log.warning)(msg)
            now = time.monotonic()
            out = pipeline.process(sampler.sample(frame), now)
            sender.send(out)
            if on_frame:
                on_frame(out)
            frames += 1
            stat_frames += 1
            if now - stat_t >= 5.0:
                log.info("%.1f fps, est %.0f mA, send errors %d",
                         stat_frames / (now - stat_t), estimate_milliamps(out), sender.errors)
                stat_t, stat_frames = now, 0
            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                stop.wait(delay)
            else:
                next_t = time.monotonic()  # fell behind: don't try to catch up in a burst
    except KeyboardInterrupt:
        pass
    finally:
        sender.blackout(sampler.count)
    return frames


def cmd_run(cfg: config_mod.Config, args: argparse.Namespace) -> int:
    layout = cfg.build_layout()
    try:
        source = make_source(cfg, args.synthetic_mode)
    except ValueError as e:
        log.error("%s", e)
        return 2
    sampler = EdgeSampler(layout, cfg.capture.sample_width, cfg.layout.leds_per_zone)
    c = cfg.color
    pipeline = ColorPipeline(c.smoothing, c.max_brightness, c.gamma, c.max_milliamps)
    sender = UdpSender(cfg.network.host, cfg.network.port, cfg.network.timeout)
    log.info("%d LEDs, %s capture, %.0f fps -> %s:%d (Ctrl-C to stop)", layout.count,
             cfg.capture.source, c.fps, cfg.network.host, cfg.network.port)
    try:
        run_loop(source, sampler, pipeline, sender, c.fps,
                 max_frames=args.frames, check_first_frames=cfg.capture.source == "mss")
    finally:
        source.close()
        sender.close()
    return 0


def cmd_check_capture(cfg: config_mod.Config, args: argparse.Namespace) -> int:
    try:
        source = MssSource(cfg.capture.monitor)
    except Exception as e:  # mss raises its own ScreenShotError
        print(f"capture failed to start: {e}")
        return 1
    try:
        t0 = time.perf_counter()
        frame = source.grab()
        grab_ms = (time.perf_counter() - t0) * 1000
    except Exception as e:
        print(f"capture failed: {e}")
        return 1
    finally:
        source.close()
    ok, msg = frame_health(frame)
    layout = cfg.build_layout()
    colors = EdgeSampler(layout, cfg.capture.sample_width).sample(frame)
    print(f"monitor {cfg.capture.monitor}: grab {grab_ms:.0f} ms")
    print(msg)
    for name, idx in (("LED 0", 0), (f"LED {layout.count // 2}", layout.count // 2)):
        r, g, b = colors[idx]
        print(f"{name}: rgb({r:.0f}, {g:.0f}, {b:.0f})")
    if not ok:
        print("Fix: System Settings > Privacy & Security > Screen & System Audio Recording, "
              "enable your terminal app, then restart the terminal.")
    return 0 if ok else 1


def cmd_test_pattern(cfg: config_mod.Config, args: argparse.Namespace) -> int:
    """Walk one lit LED around the strip to check start corner and direction."""
    n = cfg.build_layout().count
    sender = UdpSender(cfg.network.host, cfg.network.port, cfg.network.timeout)
    level = int(np.clip(args.level, 0, 255))
    print(f"walking LED 0..{n - 1} on {cfg.network.host}; LED 0 is red, every 10th is blue, "
          f"others green. Ctrl-C to stop.")
    try:
        for _ in range(args.loops):
            for i in range(n):
                frame = np.zeros((n, 3), dtype=np.uint8)
                frame[0] = (level, 0, 0)  # LED 0 stays red as an anchor
                frame[i] = (level, 0, 0) if i == 0 else (0, 0, level) if i % 10 == 0 else (0, level, 0)
                sender.send(frame)
                time.sleep(args.step)
    except KeyboardInterrupt:
        pass
    finally:
        sender.blackout(n)
        sender.close()
    return 0


def cmd_sim(cfg: config_mod.Config, args: argparse.Namespace) -> int:
    from .sim import sim_main

    return sim_main(args, cfg.build_layout(), args.port or cfg.network.port)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ambisync", description=__doc__)
    p.add_argument("--config", help="path to ambisync.toml (default: ./ambisync.toml if present)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def net(sp):
        sp.add_argument("--host", help="ESP32 / WLED host (default ambisync.local)")
        sp.add_argument("--port", type=int, help="UDP port (default 21324)")

    r = sub.add_parser("run", help="capture the screen and stream to the strip")
    net(r)
    r.add_argument("--source", choices=("mss", "synthetic"))
    r.add_argument("--synthetic-mode", default="rainbow", choices=("rainbow", "edges", "solid"))
    r.add_argument("--monitor", type=int, help="mss monitor index (1 = primary)")
    r.add_argument("--fps", type=float)
    r.add_argument("--brightness", type=float, help="max brightness 0..1")
    r.add_argument("--smoothing", type=float, help="EMA time constant in seconds (0 = off)")
    r.add_argument("--max-ma", type=float, help="host current budget in mA")
    r.add_argument("--frames", type=int, help="stop after N frames (for testing)")

    c = sub.add_parser("check-capture", help="grab one frame and check it is real")
    c.add_argument("--monitor", type=int)

    t = sub.add_parser("test-pattern", help="walk one LED around the strip (calibration)")
    net(t)
    t.add_argument("--step", type=float, default=0.15, help="seconds per LED")
    t.add_argument("--loops", type=int, default=2)
    t.add_argument("--level", type=int, default=128)

    from .sim import add_sim_args

    s = sub.add_parser("sim", help="fake ESP32 that renders the strip in this terminal")
    add_sim_args(s)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    try:
        cfg = config_mod.load(args.config)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    g = lambda name: getattr(args, name, None)  # noqa: E731
    cfg = config_mod.override(
        cfg,
        network__host=g("host"),
        network__port=g("port") if args.cmd != "sim" else None,
        capture__source=g("source"),
        capture__monitor=g("monitor"),
        color__fps=g("fps"),
        color__max_brightness=g("brightness"),
        color__smoothing=g("smoothing"),
        color__max_milliamps=g("max_ma") if args.cmd == "run" else None,
    )
    try:
        handler = {"run": cmd_run, "check-capture": cmd_check_capture,
                   "test-pattern": cmd_test_pattern, "sim": cmd_sim}[args.cmd]
        return handler(cfg, args)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
