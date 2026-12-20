# ambisync

**Your monitor, bleeding onto the wall.** ambisync turns a $10 ESP32 and a WS2812B strip into
real-time bias lighting that follows every frame on your Mac: 30 fps, 112 independently
coloured zones, smoothed, current-capped, over WiFi, no cables to the desk. It speaks the
WLED realtime protocol, so it also drives any stock WLED controller out of the box.

<!-- DEMO GIF: record with the strip running behind the monitor, then save as docs/demo.gif.
     macOS: Cmd+Shift+5 → record selected portion → convert:
       ffmpeg -i demo.mov -vf "fps=15,scale=720:-1:flags=lanczos" -loop 0 docs/demo.gif
     Then delete this comment. -->
![ambisync demo](docs/demo.gif)

```
 macOS (Python)                                     ESP32 (FastLED)
 ┌──────────────────────────────────────┐  WiFi     ┌──────────────────────────┐
 │ screen capture (mss)                 │  UDP      │ WLED realtime parser     │
 │  → edge bands → 112 zone means       │  21324    │  → power limiter (3 A)   │──► WS2812B
 │  → EMA smoothing → brightness        │ ───────►  │  → timeout fade to black │
 │  → gamma 2.2 → current budget → UDP  │  DRGB     │                          │
 └──────────────────────────────────────┘           └──────────────────────────┘
          no hardware? `ambisync sim` is a fake ESP32 that renders the strip in your terminal
```

## Parts

- ESP32 DevKit (classic ESP32-WROOM-32; S3/C3 work with a board-id change)
- WS2812B strip (RGBIC / individually addressable), 5 V. Default config: 112 LEDs at 60 LED/m
- 5 V power supply, 4 A for 112 LEDs (see [docs/WIRING.md](docs/WIRING.md) for other sizes)
- 74AHCT125 level shifter, 330 Ω resistor, 1000 µF ≥6.3 V capacitor, inline fuse

Wiring and power: **[docs/WIRING.md](docs/WIRING.md)**. Read it before plugging anything in.

## Quickstart (no hardware needed)

Needs [uv](https://docs.astral.sh/uv/) and Python ≥ 3.11.

```bash
uv sync
uv run pytest                 # 92 tests: zone mapping, pipeline, protocol, firmware parser, end-to-end
```

Terminal A, the fake ESP32:

```bash
uv run ambisync sim
```

Terminal B, a generated rainbow (no Screen Recording permission needed):

```bash
uv run ambisync run --source synthetic --host 127.0.0.1
```

Terminal A shows a ring of LEDs rotating through the rainbow at ~30 fps with the estimated
current. Ctrl-C in B blacks the ring out at once; kill B any other way and the ring fades within ~2.5 s.

## Real screen capture

1. **Grant permission:** System Settings → Privacy & Security → Screen & System Audio Recording →
   enable your terminal app (Terminal, iTerm, Ghostty…). Restart the terminal.
2. **Check it:**

   ```bash
   uv run ambisync check-capture
   ```

   You want `capture OK` and a non-grey mean colour. A `uniform grey` or `black` warning means the
   permission is missing, or mss's capture path is not returning real pixels on your macOS
   (see Troubleshooting).
3. **Run it** against the simulator, then put a red full-screen image up. The ring goes red.

   ```bash
   uv run ambisync run --host 127.0.0.1
   ```

## Flash the ESP32

```bash
cp firmware/include/secrets.example.h firmware/include/secrets.h   # then edit WiFi SSID/password
```

Set `LED_COUNT` in `firmware/platformio.ini` to your real LED count, then:

**PlatformIO**

```bash
cd firmware
pio run -t upload && pio device monitor
```

**arduino-cli** (ESP32 core 3.x and FastLED ≥ 3.10 installed)

```bash
mkdir -p /tmp/ambisync && cp firmware/src/main.cpp /tmp/ambisync/ambisync.ino \
  && cp firmware/src/wled_parse.h firmware/include/secrets.h /tmp/ambisync/
arduino-cli compile --fqbn esp32:esp32:esp32 /tmp/ambisync
arduino-cli upload  --fqbn esp32:esp32:esp32 -p /dev/cu.usbserial-XXXX /tmp/ambisync
```

(Without PlatformIO's build flags, edit the `#define` defaults at the top of the sketch.)

The serial monitor prints the IP and `ambisync.local`. Boot colours on the first 8 LEDs:
dim blue = connecting, dim red = no WiFi yet (keeps retrying), green flash = connected.

Then:

```bash
uv run ambisync run              # host defaults to ambisync.local
```

## Calibrate the layout

Copy the example config and set your LED counts per edge:

```bash
cp ambisync.example.toml ambisync.toml
uv run ambisync test-pattern
```

`test-pattern` walks one lit LED around the strip. LED 0 stays red; every 10th LED is blue.

- LED 0 should sit at `layout.start` (default `bottom-left`, seen from the front).
- The walker should move in `layout.direction` (default `cw`: up the left edge, across the top).
- Wrong corner? Change `start`. Going the wrong way? Flip `direction`.
  Starts mid-edge? Set `offset`. Gap behind the stand? Set `bottom_gap`.

## Config

Every key is documented in [`ambisync.example.toml`](ambisync.example.toml). CLI flags override it:

| Flag | Meaning |
|---|---|
| `--host`, `--port` | ESP32 / WLED address (default `ambisync.local:21324`) |
| `--source mss\|synthetic` | real capture or generated frames |
| `--monitor N` | which display (1 = primary) |
| `--fps`, `--brightness`, `--smoothing`, `--max-ma` | rate, ceiling 0–1, EMA seconds, current budget |
| `--config PATH` | use another TOML file |

## Works with WLED

The wire format is WLED's UDP realtime (DRGB ≤ 490 LEDs, DNRGB chunks above that, 2 s timeout).
Point `--host` at any WLED device and it follows your screen, no custom firmware needed.
The ambisync firmware also accepts WARLS, so Prismatik/Hyperion-style WLED senders can drive it.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `check-capture`: uniform grey / black | Grant Screen Recording (above) and restart the terminal. If it persists with permission granted, mss's CoreGraphics path is not working on your macOS; the fix is a ScreenCaptureKit `FrameSource` (the `FrameSource` interface in `host/ambisync/sources.py` is ready for it). |
| Colours wrong (red shows as green) | Strip isn't GRB: change `COLOR_ORDER` in `platformio.ini` (e.g. `RGB`). |
| First LED flickers, random colours | Missing common ground or 3.3 V data too weak: add the 74AHCT125 and the 330 Ω resistor. |
| Far end goes yellow on white | Voltage drop: inject power at the far end. |
| Laggy / stuttering | Weak WiFi. The firmware disables modem sleep already; move the ESP32 closer or use a 2.4 GHz-only SSID. |
| `cannot resolve ambisync.local` | Use the IP from the serial monitor: `--host 192.168.x.y`. |
| Too twitchy / too slow | `--smoothing 0.25` (calmer) or `--smoothing 0.05` (snappier). |

## Layout of this repo

```
host/ambisync/   layout.py sampler.py pipeline.py protocol.py sender.py sources.py sim.py cli.py config.py
tests/           pytest suite (zone mapping, sampler, pipeline, protocol, firmware parser, end-to-end)
firmware/        PlatformIO project: src/main.cpp, src/wled_parse.h, include/secrets.example.h
docs/WIRING.md   wiring diagram, PSU sizing, parts, don'ts
```
