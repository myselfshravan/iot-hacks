# Wiring and power: 5 V WS2812B strip + ESP32

**Bottom line:** power the strip from its own 5 V supply, never through the ESP32. Share ground.
Put a level shifter, a series resistor and a big capacitor on the strip side.

## Diagram

```
 5 V 4 A PSU
   +5V ──[FUSE 5 A]──┬──────────────┬──────────────────┬─────────────► strip +5V (start)
                     │              │                  └─────────────► strip +5V (far end, injection)
                     │          + ══╪══ 1000 µF ≥6.3 V  (at the strip start)
                     │          -   │
   GND ──────────────┼──────────────┴──┬───────────────┬─────────────► strip GND (start)
                     │                 │               └─────────────► strip GND (far end)
                     │                 │
                     │   74AHCT125     │
                     ├──► VCC          │
                     │    GND ◄────────┤
                     │    1OE ◄────────┤   (tie low = enabled)
   ESP32 DevKit      │                 │
     GPIO16 ────────────► 1A    1Y ────────[330 Ω]──────────────────► strip DIN
     GND ─────────────────────────────►┘   (common ground)
     5V/VIN ◄────────┘   (optional: run the ESP32 from the same PSU)
```

- **(opt.)** You may feed the ESP32 from the same PSU via its 5V/VIN pin. **Do not** also
  plug in USB at the same time unless your board has a diode on VIN (most DevKits do; check).
  For flashing, unplug the PSU→VIN wire or power everything from the PSU and use USB data only.
- Keep the data wire from the shifter to the strip short (<30 cm is comfortable).

## Power budget

WS2812B worst case is **60 mA per LED at full white** (20 mA per colour channel).

| LEDs | Worst case (full white) | Suggested PSU | Firmware cap `LED_MAX_MA` | Host `max_milliamps` |
|-----:|------------------------:|--------------:|--------------------------:|---------------------:|
|   60 | 3.6 A | 5 V 3 A  | 2000 | 1800 |
|  112 (default) | 6.7 A | **5 V 4 A** | **3000** | **2500** |
|  150 | 9.0 A | 5 V 6 A  | 4500 | 4000 |
|  240 | 14.4 A | 5 V 10 A | 8000 | 7000 |

Ambient lighting rarely gets near full white (screen edges average out, and the default
`max_brightness = 0.8` plus gamma 2.2 cuts it to about 60 % of drive anyway), so a supply
sized at about half the worst case, with the firmware cap below the PSU rating, is safe.

**Two caps, two layers:**
1. The host scales each frame to `color.max_milliamps` (estimated after gamma).
2. The firmware's `FastLED.setMaxPowerInVoltsAndMilliamps(5, LED_MAX_MA)` is the hard limit.
   It applies even if a foreign tool (Prismatik, a WLED app) sends full white.
   Keep `LED_MAX_MA` ≤ ~75 % of the PSU rating.

## Parts and why

| Part | Why |
|---|---|
| 5 V PSU (4 A for 112 LEDs) | ESP32 USB/5V pin can supply ~500 mA; the strip needs amps. |
| Inline fuse, 5 A (slightly above PSU rating) | A shorted strip on a 5 V brick will melt wires before the PSU folds back. |
| 1000 µF ≥ 6.3 V electrolytic, across +5V/GND at the strip input | Absorbs the inrush when the strip powers up; protects the first pixel. |
| 300–500 Ω resistor in series with DIN, at the strip end | Damps ringing on the data line; protects the first pixel's input. |
| 74AHCT125 (or 74HCT245) level shifter | ESP32 outputs 3.3 V. The original WS2812B datasheet needs 0.7 × VDD = 3.5 V for a logic high on 5 V. Direct 3.3 V drive often works, but varies by batch and by wire length. |
| Common ground | Data is referenced to ground: ESP32 GND, shifter GND, PSU GND and strip GND must all join. |
| Power injection at both ends | Thin strip copper drops voltage; far LEDs turn yellow/brown on white. Keep every pixel within about 1 m of a feed. A 1.9 m loop around a 27" monitor: feed both ends. |

## Don'ts

- Don't power the strip from the ESP32's 5V pin or from USB.
- Don't connect or disconnect the strip while it is powered. Ground first, then power, then data.
- Don't run the data line without a common ground (flicker, random colours, dead first pixel).
- Don't skip the fuse on supplies above ~2 A.
- Don't trust "direct 3.3 V works" as permanent: if you see flicker or the first LED is wrong, add the shifter.

## Direct-drive fallback (no shifter on hand)

Wire GPIO16 → 330 Ω → DIN directly. Often fine for short runs. If the first LED flickers,
a common trick is a "sacrificial pixel": power one WS2812B from ~4.3 V (5 V through a diode)
next to the ESP32 and use its DOUT as the data line to the strip.
