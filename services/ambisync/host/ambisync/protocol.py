"""WLED UDP realtime encoder (https://kno.wled.ge/interfaces/udp-realtime/).

Byte 0 is the protocol, byte 1 the timeout in seconds (255 = never).
  DRGB  (2): RGB triplets from byte 2, up to 490 LEDs.
  DNRGB (4): big-endian start index in bytes 2-3, RGB from byte 4, up to 489 LEDs.
Colours are always R, G, B on the wire; strip colour order is the firmware's job.
"""

from __future__ import annotations

import numpy as np

WARLS = 1
DRGB = 2
DNRGB = 4

DRGB_MAX = 490
DNRGB_MAX = 489
DEFAULT_TIMEOUT_S = 2


def encode(colors: np.ndarray, timeout: int = DEFAULT_TIMEOUT_S) -> list[bytes]:
    """(n, 3) uint8 RGB -> list of UDP payloads (one DRGB, or several DNRGB chunks)."""
    arr = np.ascontiguousarray(colors, dtype=np.uint8)
    if arr.ndim != 2 or arr.shape[1] != 3:
        raise ValueError(f"expected (n, 3) colours, got {arr.shape}")
    if not 0 <= timeout <= 255:
        raise ValueError("timeout must be 0..255")
    n = arr.shape[0]
    if n > 65535:
        raise ValueError("too many LEDs for DNRGB")
    if n <= DRGB_MAX:
        return [bytes((DRGB, timeout)) + arr.tobytes()]
    packets = []
    for start in range(0, n, DNRGB_MAX):
        chunk = arr[start:start + DNRGB_MAX]
        packets.append(bytes((DNRGB, timeout, start >> 8, start & 0xFF)) + chunk.tobytes())
    return packets
