// Native harness for the firmware's WLED parser (used by tests/test_firmware_parser.py).
//
// stdin:  u16 numLeds (little-endian), then packets as [u16 len LE][len bytes]...
// stdout: one line per packet, "OK <timeout>" or "BAD", then "LEDS <hex rgb...>".
#include <stdio.h>

#include <vector>

#include "../src/wled_parse.h"

static bool readU16(unsigned* out) {
  int a = getchar(), b = getchar();
  if (a == EOF || b == EOF) return false;
  *out = unsigned(a) | (unsigned(b) << 8);
  return true;
}

int main() {
  unsigned numLeds = 0;
  if (!readU16(&numLeds)) return 2;
  std::vector<uint8_t> leds(size_t(numLeds) * 3, 0);
  unsigned len;
  while (readU16(&len)) {
    std::vector<uint8_t> pkt(len);
    if (len && fread(pkt.data(), 1, len, stdin) != len) return 3;
    uint8_t timeout = 0;
    bool ok = parseWledPacket(pkt.data(), pkt.size(), numLeds, &timeout,
                              [&](size_t i, uint8_t r, uint8_t g, uint8_t b) {
                                leds[i * 3] = r;
                                leds[i * 3 + 1] = g;
                                leds[i * 3 + 2] = b;
                              });
    if (ok) printf("OK %u\n", timeout);
    else printf("BAD\n");
  }
  printf("LEDS ");
  for (uint8_t v : leds) printf("%02x", v);
  printf("\n");
  return 0;
}
