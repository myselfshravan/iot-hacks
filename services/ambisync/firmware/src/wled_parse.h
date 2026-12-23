// WLED realtime UDP packet parser. Pure C++ (no Arduino), so it is also
// compiled natively by tests/test_firmware_parser.py against the host encoder.
//
//   1 WARLS  [1, timeout, (index, r, g, b)*]
//   2 DRGB   [2, timeout, (r, g, b)*]                     up to 490 LEDs
//   4 DNRGB  [4, timeout, start_hi, start_lo, (r, g, b)*]  up to 489 LEDs per packet
#pragma once

#include <stddef.h>
#include <stdint.h>

// Calls set(index, r, g, b) for every LED below numLeds. Returns false (and
// calls nothing) for malformed packets. On success *timeoutOut = byte 1.
template <typename SetFn>
bool parseWledPacket(const uint8_t* p, size_t len, size_t numLeds, uint8_t* timeoutOut,
                     SetFn set) {
  if (len < 2) return false;
  const uint8_t proto = p[0];
  if (proto == 1) {  // WARLS
    const size_t body = len - 2;
    if (body == 0 || body % 4) return false;
    for (size_t o = 2; o < len; o += 4) {
      if (p[o] < numLeds) set(size_t(p[o]), p[o + 1], p[o + 2], p[o + 3]);
    }
  } else if (proto == 2) {  // DRGB
    const size_t body = len - 2;
    if (body == 0 || body % 3 || body / 3 > 490) return false;
    size_t n = body / 3;
    if (n > numLeds) n = numLeds;
    for (size_t i = 0; i < n; i++) {
      const uint8_t* c = p + 2 + i * 3;
      set(i, c[0], c[1], c[2]);
    }
  } else if (proto == 4) {  // DNRGB
    if (len < 4) return false;
    const size_t start = (size_t(p[2]) << 8) | p[3];
    const size_t body = len - 4;
    if (body == 0 || body % 3 || body / 3 > 489) return false;
    const size_t n = body / 3;
    for (size_t i = 0; i < n && start + i < numLeds; i++) {
      const uint8_t* c = p + 4 + i * 3;
      set(start + i, c[0], c[1], c[2]);
    }
  } else {
    return false;
  }
  *timeoutOut = p[1];
  return true;
}
