"""Fake ESP32: a WLED-realtime UDP receiver that behaves like the firmware.

- Its packet parser is written independently of ``protocol.encode`` so the
  round-trip tests catch protocol mismatches. Standard library only.
- It emulates the firmware rules: honour the timeout byte, fade to black when
  it expires, and cap current like FastLED's power limiter.
- It renders the strip as a truecolor ring in the terminal, or runs headless
  for tests (``Simulator.start()`` / ``frame()`` / ``stop()``).
"""

from __future__ import annotations

import argparse
import shutil
import socket
import sys
import threading
import time

from . import WLED_PORT
from .layout import Layout

FADE_S = 0.5          # firmware fades to black over this long after the timeout
MA_PER_CHANNEL = 20.0  # same model as the firmware and host

RGB = tuple[int, int, int]


def parse_packet(data: bytes, num_leds: int) -> tuple[int, list[tuple[int, RGB]]] | None:
    """Return (timeout_s, [(index, (r, g, b)), ...]) or None when malformed.

    Indices at or beyond num_leds are dropped, as the firmware does.
    """
    if len(data) < 2:
        return None
    proto, timeout = data[0], data[1]
    updates: list[tuple[int, RGB]] = []
    if proto == 1:  # WARLS: [idx, r, g, b]*
        body = data[2:]
        if len(body) == 0 or len(body) % 4:
            return None
        for o in range(0, len(body), 4):
            idx = body[o]
            if idx < num_leds:
                updates.append((idx, (body[o + 1], body[o + 2], body[o + 3])))
    elif proto == 2:  # DRGB: [r, g, b]* from index 0
        body = data[2:]
        if len(body) == 0 or len(body) % 3 or len(body) // 3 > 490:
            return None
        for i in range(min(len(body) // 3, num_leds)):
            o = i * 3
            updates.append((i, (body[o], body[o + 1], body[o + 2])))
    elif proto == 4:  # DNRGB: start_hi, start_lo, [r, g, b]*
        if len(data) < 4:
            return None
        start = (data[2] << 8) | data[3]
        body = data[4:]
        if len(body) == 0 or len(body) % 3 or len(body) // 3 > 489:
            return None
        for i in range(len(body) // 3):
            idx = start + i
            if idx >= num_leds:
                break
            o = i * 3
            updates.append((idx, (body[o], body[o + 1], body[o + 2])))
    else:
        return None
    return timeout, updates


def power_limit(leds: list[RGB], max_ma: float) -> tuple[list[RGB], float]:
    """Scale like FastLED's limiter. Returns (scaled leds, estimated mA before scaling)."""
    total = sum(r + g + b for r, g, b in leds)
    ma = total / 255.0 * MA_PER_CHANNEL
    if ma <= max_ma or ma == 0:
        return list(leds), ma
    s = max_ma / ma
    return [(int(r * s), int(g * s), int(b * s)) for r, g, b in leds], ma


class Simulator:
    def __init__(self, num_leds: int, port: int = WLED_PORT, bind: str = "127.0.0.1",
                 max_ma: float = 3000.0, clock=time.monotonic):
        self.num_leds = num_leds
        self.port = port
        self.bind = bind
        self.max_ma = max_ma
        self.clock = clock
        self._leds: list[RGB] = [(0, 0, 0)] * num_leds
        self._lock = threading.Lock()
        self._last_rx: float | None = None
        self._timeout = 2
        self.packets = 0
        self.dropped = 0
        self.last_ma = 0.0
        self._rx_times: list[float] = []
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # --- packet handling -------------------------------------------------
    def handle(self, data: bytes, now: float | None = None) -> bool:
        parsed = parse_packet(data, self.num_leds)
        if parsed is None:
            self.dropped += 1
            return False
        now = self.clock() if now is None else now
        timeout, updates = parsed
        with self._lock:
            leds = self._leds
            for idx, rgb in updates:
                leds[idx] = rgb
            self._timeout = timeout
            self._last_rx = now
            self.packets += 1
            self._rx_times.append(now)
            if len(self._rx_times) > 120:
                del self._rx_times[:-120]
        return True

    def frame(self, now: float | None = None) -> list[RGB]:
        """What the strip shows right now: after timeout fade and power limit."""
        now = self.clock() if now is None else now
        with self._lock:
            leds = list(self._leds)
            last, timeout = self._last_rx, self._timeout
        level = 1.0
        if last is not None and timeout != 255:
            over = now - last - max(1, timeout)
            if over > 0:
                level = max(0.0, 1.0 - over / FADE_S)
        if last is None:
            level = 0.0
        if level < 1.0:
            leds = [(int(r * level), int(g * level), int(b * level)) for r, g, b in leds]
        out, self.last_ma = power_limit(leds, self.max_ma)
        return out

    def fps(self) -> float:
        with self._lock:
            t = list(self._rx_times)
        if len(t) < 2 or t[-1] == t[0]:
            return 0.0
        if self.clock() - t[-1] > 1.0:
            return 0.0
        return (len(t) - 1) / (t[-1] - t[0])

    # --- network ---------------------------------------------------------
    def start(self) -> "Simulator":
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.bind, self.port))
        sock.settimeout(0.1)
        self.port = sock.getsockname()[1]  # resolves port 0 -> real port for tests
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._rx_loop, name="ambisync-sim", daemon=True)
        self._thread.start()
        return self

    def _rx_loop(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                data, _ = self._sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            self.handle(data)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        if self._sock:
            self._sock.close()
            self._sock = None


# --- terminal rendering ------------------------------------------------------
def ring_cells(layout: Layout, max_cols: int) -> tuple[int, int, list[tuple[int, int]]]:
    """Map each LED index to a (col, row) cell on a rectangle with the screen's edge counts."""
    # one cell per LED: top/bottom LEDs on the first/last row, left/right on the first/last
    # column, corners left empty. Cells are two characters wide so they look square.
    cols = min(max(layout.top, layout.bottom, 1) + 2, max(4, max_cols // 2))
    rows = max(layout.left, layout.right, 1) + 2
    cells = []
    for z in layout.zones():
        cx, cy = z.center
        if z.edge in ("top", "bottom"):
            col = 1 + min(cols - 3, int(cx * (cols - 2)))
            cells.append((col, 0 if z.edge == "top" else rows - 1))
        else:
            row = 1 + min(rows - 3, int(cy * (rows - 2)))
            cells.append((0 if z.edge == "left" else cols - 1, row))
    return cols, rows, cells


def render(leds: list[RGB], cols: int, rows: int, cells: list[tuple[int, int]], color: bool) -> str:
    grid: list[list[str]] = [["  "] * cols for _ in range(rows)]
    for (c, r), (red, g, b) in zip(cells, leds):
        if color:
            grid[r][c] = f"\x1b[38;2;{red};{g};{b}m██\x1b[0m"
        else:
            shade = " .:-=+*#%@"[min(9, (red + g + b) * 10 // 766)]
            grid[r][c] = shade * 2
    return "\n".join("".join(row) for row in grid)


def run_terminal(sim: Simulator, layout: Layout, refresh_hz: float = 20.0,
                 headless: bool = False) -> None:
    color = sys.stdout.isatty()
    cols, rows, cells = ring_cells(layout, shutil.get_terminal_size((100, 40)).columns)
    if not headless and color:
        sys.stdout.write("\x1b[2J\x1b[?25l")
    try:
        last_stat = 0.0
        while True:
            leds = sim.frame()
            stats = (f"udp :{sim.port}  leds {sim.num_leds}  fps {sim.fps():5.1f}  "
                     f"packets {sim.packets}  dropped {sim.dropped}  "
                     f"est {sim.last_ma:6.0f} mA (cap {sim.max_ma:.0f})")
            if headless or not color:
                # no tty: one stats line (plus an ASCII ring unless headless) per second
                now = time.monotonic()
                if now - last_stat >= 1.0:
                    last_stat = now
                    if not headless:
                        print(render(leds, cols, rows, cells, color=False))
                    print(stats, flush=True)
            else:
                sys.stdout.write("\x1b[H" + render(leds, cols, rows, cells, color) + "\n"
                                 + stats + "\x1b[K\n")
                sys.stdout.flush()
            time.sleep(1.0 / refresh_hz)
    except KeyboardInterrupt:
        pass
    finally:
        if not headless and color:
            sys.stdout.write("\x1b[0m\x1b[?25h\n")
        sim.stop()


def add_sim_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--bind", default="127.0.0.1",
                   help="address to listen on (0.0.0.0 to accept from other machines)")
    p.add_argument("--port", type=int, default=None, help=f"UDP port (default {WLED_PORT})")
    p.add_argument("--max-ma", type=float, default=3000.0,
                   help="emulated firmware current cap in mA (default 3000)")
    p.add_argument("--headless", action="store_true", help="print stats only, no ring")


def sim_main(args: argparse.Namespace, layout: Layout, port: int) -> int:
    sim = Simulator(layout.count, port=port, bind=args.bind, max_ma=args.max_ma)
    try:
        sim.start()
    except OSError as e:
        print(f"cannot listen on {args.bind}:{port}: {e}", file=sys.stderr)
        return 1
    print(f"fake ESP32 listening on udp://{args.bind}:{sim.port} for {layout.count} LEDs",
          file=sys.stderr)
    run_terminal(sim, layout, headless=args.headless)
    return 0


def main(argv: list[str] | None = None) -> int:
    from . import config

    p = argparse.ArgumentParser(prog="ambisync-sim", description="fake ESP32 (WLED realtime UDP)")
    p.add_argument("--config", help="path to ambisync.toml (for the LED layout)")
    add_sim_args(p)
    args = p.parse_args(argv)
    cfg = config.load(args.config)
    return sim_main(args, cfg.build_layout(), args.port or cfg.network.port)


if __name__ == "__main__":
    raise SystemExit(main())
