# iot-hacks

[![CI](https://github.com/myselfshravan/iot-hacks/actions/workflows/ci.yml/badge.svg)](https://github.com/myselfshravan/iot-hacks/actions/workflows/ci.yml)

**Three working smart-home devices on ₹420 ESP32 boards, built by a software engineer who started with zero electronics experience.** A screen-following Ambilight for under ₹1,000. An AI desk pet with an LLM brain. An AC remote whose IR protocol I reverse-engineered from scratch, now answering to Alexa.

**Latest build: a DIY Ambilight for under ₹1,000.** 102 LEDs around a monitor, one ESP32, firmware written from scratch. A new colour hits the strip **~75 ms** after the screen changes.

[![Anime fight on the DIY Ambilight](docs/ambilight.gif)](https://youtu.be/OhIqszJstaU)

▶ [Anime fight](https://youtu.be/OhIqszJstaU) · [Houdini fluid simulation](https://youtube.com/shorts/ALgWMjIhsi8) · [Full build story](https://blog.shravanrevanna.me/i-built-my-own-ambilight-for-under-1k)

## The devices

| Device | What it does | Status |
|---|---|---|
| **[Ambient lights](firmware/ambient-lights/README.md)** | 102 WS2812B LEDs around a 24" monitor, following the screen live over Wi-Fi. A new colour reaches the strip about 75 ms after HyperHDR sends it. Effects from a phone page or the terminal. | Working |
| **[Dexi](firmware/dexi/README.md)** | AI desk pet on a 1.8" TFT: animated face, moods, touch, and an [LLM brain](services/dexi-brain/README.md) with memory. Runs on the same ESP32 as the lights. | Working |
| **IR hub** ([`firmware/ir-hub`](firmware/ir-hub/ir-hub.ino)) | Replicates IR remotes over Wi-Fi. Its main app, **Kelvin**, is a Wi-Fi + Alexa remote for a WAVESS-controlled Daikin FCU. The IR protocol was reverse-engineered from scratch, so Kelvin synthesises any AC state, checks every send, and follows the physical remote. | Working |

## Highlights

### 🌈 Ambilight: from over half a second of lag to ~75 ms

The first version painted colours 0.5–1.3 s late and dropped about two thirds of the packets. The culprit: Dexi's face redraw (`drawRGBBitmap`) took **287 ms a frame**, and the strip only runs between frames. One block `writePixels` call later, the loop gap is about 30 ms and the strip starts changing **~75 ms** after a colour change. `/light` now reports the worst loop stall so a regression shows up immediately.

### 🐾 Dexi: a desk pet that thinks

A [brain on the Mac](services/dexi-brain/README.md) knows the time, the weather, whether you're at your desk and which app is in front. It asks any OpenAI-compatible LLM (OpenAI, Anthropic, Grok, local Ollama) what Dexi feels and says, and remembers things across days. Touch is read by shape: a boop, quick taps, drumming (Dexi gets annoyed) or a long hold (Dexi purrs). The ESP32 animates locally, so the face keeps living when the brain is offline.

### ❄️ Kelvin: an AC remote that knows the AC heard it

The WAVESS remote speaks a 40-bit IR protocol that no library recognises. I [decoded it from raw captures](captures/wavess-protocol.md), so Kelvin builds any AC state from a model instead of replaying recordings. Then it closes the loop:

- **Echo check.** The hub's own IR receiver listens to every frame it sends. If it didn't hear it, Kelvin resends, up to 3 attempts.
- **Proof the AC reacted.** A DHT22 in the outlet air confirms the air moved ≥1.5 °C within 3 minutes.
- **Follows the physical remote**, so the app never drifts out of sync.
- **"Alexa, turn on Room AC"** works, plus a phone page, timers and a sleep mode.
- **Built to stay up:** Wi-Fi reconnects with backoff, a 30 s watchdog, AC state that survives reboots, and a `/health` endpoint.

## How the Ambilight works

```text
Mac (HyperHDR)  ->  Wi-Fi (UDP)  ->  ESP32  ->  102 WS2812B LEDs
                                       |
                                       +--> Dexi's face on the TFT
```

HyperHDR averages a zone of the screen for each LED and streams the colours. The ESP32 paints them with a 1.9 A power cap, so a small 5 V 2 A adapter is enough. When the stream stops, the strip falls back to its own effect, or to Dexi's mood colour.

## Parts for the Ambilight

| Part | Cost |
|---|---|
| ESP32 30-pin dev board | about ₹420 |
| WS2812B strip, 60 LEDs/m, 2 m | ₹449 |
| 5 V 2 A adapter | any you have |
| 220 Ω resistor | a few rupees |

Wiring: [`docs/wiring.md`](docs/wiring.md). Setup: [`firmware/ambient-lights/README.md`](firmware/ambient-lights/README.md).

## Build it

You need [arduino-cli](https://arduino.github.io/arduino-cli/) with the `esp32:esp32` core (3.3.12), plus these libraries:

- IRremoteESP8266 2.9.0
- Espalexa 2.7.0
- Adafruit DHT sensor library 1.4.7
- Adafruit ST7735 and ST7789, with Adafruit GFX
- Adafruit NeoPixel 1.15.5

The shared `WifiLink` library lives in `libraries/` and the Makefile passes it in for you.

```sh
cp firmware/dexi/secrets.example.h firmware/dexi/secrets.h   # add your Wi-Fi details
make flash APP=dexi        # build + flash over USB
make ota APP=dexi          # later updates over Wi-Fi
make lights DO=start       # open HyperHDR and follow the screen
make lights DO=stop        # quit HyperHDR
make check                 # compile every sketch
```

## Hard-won lessons

- **Never do slow work inside an Espalexa callback.** Sending IR there blocks Alexa's state poll. Queue the command and send it from `loop()`.
- **Never rewrite the value Alexa just set**, or Alexa announces "device is malfunctioning".
- **A slow display kills an LED strip that shares its loop.** Measure the loop gap before blaming Wi-Fi.
- **Change one HyperHDR setting at a time.** Four "improvements" at once made sync seconds late, and the culprit was never isolated.

## Repo map

| Path | What |
|---|---|
| `firmware/` | Production sketches, one folder per device |
| `services/dexi-brain/` | Dexi's Python brain, runs on the Mac |
| `libraries/` | Arduino libraries shared by the firmware |
| `captures/` | Reverse-engineered IR protocols and raw logs |
| `docs/` | Wiring, hardware, parts and [build history](docs/journal.md) |
| `experiments/` | Lab notebook of one-off sketches |
| `tools/` | Serial logging, web embedding, `lights.sh` |

Current status: [`HANDOFF.md`](HANDOFF.md). Contributor and agent notes: [`CLAUDE.md`](CLAUDE.md).

## License

[MIT](LICENSE)
