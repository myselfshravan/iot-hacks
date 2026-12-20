# Kelvin status: what the page knows about the real AC

Added 2026-12-20. Code: `firmware/ir-hub/src/ac/verifier.*` (rules),
`src/ac/reaction_check.h` (sensor interface), `src/sensors/climate.*` (DHT),
`src/sensors/power_sense.*` (CT clamp). Host test: `make test`.

## The problem
The phone page used to show the **last command sent** as if it were the AC's state.
The hub's IR echo only proves that the hub's *own* receiver heard its LED. It does
not prove the FCU heard it. The physical remote out of the hub's view, the AC's own
timer, or a power cut all change the AC without the hub knowing.

## One status, from evidence
`/state` gains `status` and `status_reason`. The page shows them as one pill plus a
short line of text.

| `status` | Pill | Means |
|---|---|---|
| `unknown` | Unknown | The hub rebooted. The AC may have changed while it was down. |
| `sent` | Sent | The hub heard its own frame, but no sensor can judge this change (for example a setpoint step with no power sensor). |
| `checking` | Checking… | A sensor is watching for the AC's reaction. |
| `verified` | Verified ✓ | A sensor saw the AC react as expected, or the power sensor agrees with the state. |
| `unverified` | Not confirmed | The IR was not heard, a sensor saw no reaction, or the power sensor disagrees. The Power button then reads **"On?"** / **"Off?"** with a dashed red outline, and a **Resend** button appears. |

Old fields stay, unchanged in meaning: `echo_ok`, `confirm` (DHT only). New fields:
`power_sensed` (`null` with no CT), `cmd_same` (false = the physical remote changed
the state since the hub last sent), `resends`.

## Rules
On every send (app, Alexa, serial) or frame adopted from the physical remote:
1. Echo missed after 3 attempts → `unverified` ("IR not heard by hub").
2. Otherwise arm every sensor that can judge the change:
   - **Power sensor** (if fitted): expects on/off to match, judged 8 s later.
   - **DHT in the outlet air** (if reading): only when cooling starts or stops.
     Expects ≥1.5 °C of movement within 3 min.
3. Some sensor armed → `checking`. None → `sent`.
4. A sensor confirms → `verified` at once. Slower sensors keep watching, and a later
   contradiction still turns it `unverified`.
5. The power sensor disagrees → the hub **resends once by itself**, then re-checks.
   Disagrees again → `unverified` ("AC seems OFF" / "AC seems ON").
   The DHT timing out → `unverified` ("no air change in 3 min"). There is **no automatic
   resend** from the DHT: an AC that changes by itself minutes after a tap would surprise you.
6. Between commands, with a power sensor: sensed on/off disagrees with the state for
   30 s → `unverified`. Agrees for 30 s → `verified`. Agreement can lift `unknown`, `sent`
   or a power-based `unverified`. It can't clear "IR not heard" or a missed air reaction,
   because a setpoint change isn't visible in on/off.
7. After a reboot → `unknown` until rule 6 (or a new command) gives evidence.

The sensor never **rewrites** the state, and Alexa is never told "unverified". Alexa's
dimmable-light model has no "unknown", and rewriting its value makes Alexa say "device
is malfunctioning" (see `HANDOFF.md`).

**Resend** (page button, `GET /resend`, serial `resend`) sends the current state again.
WAVESS frames carry the full state, so repeating one is safe. After `unverified` it
re-expects the same air movement. Otherwise only the power sensor judges it.

The last state the hub transmitted is stored in flash under the NVS key `"cmd"`, next to
the existing `"ac"` (the believed state). Boards flashed before this change keep their state.

## Without new hardware (today)
Only the DHT can judge, and only cooling on/off. So after flashing:
- Power on/off in Cool or Dry: `Checking…` then `Verified ✓` or `Not confirmed`, **if
  the DHT sits in the FCU's outlet air**.
- Setpoint, fan, timer, sleep changes: `Sent`. That is honest: nothing can confirm them.

## The power sensor (CT clamp), proposed, NOT fitted
**Hypothesis, untested.** Part, pin, values and the FCU's current draw are all estimates.

- **Part:** SCT-013-005, a split-core current transformer with a built-in burden:
  5 A through the clamp gives 1 V AC out. It clamps around **one** conductor
  (live *or* neutral, never the whole cable, where the currents cancel).
- **Why 5 A, not 30 A:** a fan-coil unit's fan probably draws only ~0.15-0.8 A
  (hypothesis). A 30 A CT would give a few mV. To double the signal, loop the wire
  through the clamp twice.
- **Circuit** (ESP32 #1):
  ```
  3V3 ──100k──┬──100k── GND        bias point ≈ 1.65 V
              ├──10 µF── GND        (+ leg to bias point)
              └── CT lead A
  CT lead B ──────────── GPIO 34    (ADC1, input-only; 32 or 35 also work)
  ```
  The CT's 3.5 mm jack: use the tip and sleeve (`R` is unused on the SCT-013).
- **Never use an ADC2 pin** (0, 2, 4, 12-15, 25-27): ADC2 stops working while Wi-Fi is on.
- **The firmware** samples for 40 ms (two 50 Hz cycles) once a second and keeps the
  peak-to-peak millivolts. On = at or above `kPowerOnMvPp` (guess: 80 mV). Off = 20 mV
  below that. Estimate: 0.3 A → ~170 mV p-p.

### Safety
- The clamp itself never touches mains copper. But reaching **one** conductor means
  opening the FCU's supply (a spur box or the isolator). **Get an electrician to do that
  part**, with the circuit off at the breaker.
- Only the CT's low-voltage leads go to the breadboard. Nothing on the ESP32 side
  connects to mains.

## Hardware test checklist (morning)
Nothing below has been run on hardware yet. Step 0 already passes on a Mac;
rerun it after any change.

0. `make check` (all sketches compile) and `make test` (verifier scenarios pass).
1. `make flash APP=ir-hub`, then open `irhub.local`. The pill shows **Unknown** ("rebooted").
2. Put the DHT in the outlet air. In Cool, tap Power on: the pill reads `Checking…`, then
   `Verified ✓` within 3 min once the air cools. Tap 25 → 24: the pill reads `Sent`.
3. Cover the IR LED (and the receiver, so the echo misses), then tap Power. The pill shows
   `Not confirmed`, Power reads "On?" and Resend appears. Uncover and tap **Resend**:
   the AC obeys and the pill goes `Checking…` → `Verified ✓`.
4. Check for no scrolling on your phone (portrait) and on the laptop, with every status
   shown at least once.
5. "Alexa, turn on Room AC": the AC turns on, Alexa says OK, and the Control4 "AC" scene
   does not fire.
6. After an electrician fits the CT: set `kPowerSensePin = 34` and reflash. Read
   `power_mv_pp` in `/health` with the AC off, then with it on at the lowest fan speed. Set
   `kPowerOnMvPp` halfway between and reflash. Then switch the AC with the physical remote
   out of the hub's view: within ~30 s the pill reads `Not confirmed` ("AC seems ON").
   Switch it back: the pill returns to `Verified ✓`.
