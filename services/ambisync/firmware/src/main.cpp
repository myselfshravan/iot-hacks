// ambisync firmware: WLED-realtime UDP -> WS2812B, with a hard current cap.
//
// Accepts WLED realtime protocols on UDP 21324 (https://kno.wled.ge/interfaces/udp-realtime/):
//   1 WARLS  [1, timeout, (index, r, g, b)*]
//   2 DRGB   [2, timeout, (r, g, b)*]                  up to 490 LEDs
//   4 DNRGB  [4, timeout, start_hi, start_lo, (r, g, b)*] up to 489 LEDs per packet
// Byte 1 is the timeout in seconds (255 = never). When it expires the strip fades
// to black, so a crashed host never leaves the LEDs stuck on.
//
// FastLED's power limiter is the hard safety authority: even a foreign host
// sending full white cannot exceed LED_MAX_MA.

#include <Arduino.h>
#include <ESPmDNS.h>
#include <FastLED.h>
#include <WiFi.h>
#include <WiFiUdp.h>

#include "wled_parse.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Copy include/secrets.example.h to include/secrets.h and set your WiFi details"
#endif

// Defaults for builds without PlatformIO build_flags (Arduino IDE / arduino-cli).
#ifndef LED_COUNT
#define LED_COUNT 112
#endif
#ifndef LED_PIN
#define LED_PIN 16
#endif
#ifndef LED_MAX_MA
#define LED_MAX_MA 3000
#endif
#ifndef COLOR_ORDER
#define COLOR_ORDER GRB
#endif
#ifndef UDP_PORT
#define UDP_PORT 21324
#endif
#ifndef MDNS_NAME
#define MDNS_NAME "ambisync"
#endif

static const uint32_t FADE_MS = 500;           // fade-out length after the timeout
static const uint32_t WIFI_RETRY_MS = 5000;    // reconnect check interval
static const uint32_t SHOW_INTERVAL_MS = 10;   // max ~100 refreshes/s while fading
static const size_t MAX_PACKET = 1472;         // one Ethernet-MTU UDP datagram

static CRGB rxFrame[LED_COUNT];  // last colours received
static CRGB leds[LED_COUNT];   // what is shown (frame after fade)
static uint8_t rxBuf[MAX_PACKET];

static WiFiUDP udp;
static bool netUp = false;
static uint32_t lastRxMs = 0;
static uint8_t timeoutS = 2;
static bool everReceived = false;
static bool dirty = false;
static uint32_t lastShowMs = 0;
static uint32_t lastWifiCheckMs = 0;
static uint32_t packets = 0, dropped = 0;

// Parse one WLED realtime packet into rxFrame. Returns false if malformed.
static bool handlePacket(const uint8_t* p, size_t len) {
  uint8_t timeout = 0;
  bool ok = parseWledPacket(p, len, LED_COUNT, &timeout,
                            [](size_t i, uint8_t r, uint8_t g, uint8_t b) { rxFrame[i] = CRGB(r, g, b); });
  if (!ok) return false;
  timeoutS = timeout;
  lastRxMs = millis();
  everReceived = true;
  return true;
}

// 255 = full, 0 = black. Mirrors the simulator: max(1, timeout) s, then a linear fade.
static uint8_t currentLevel(uint32_t now) {
  if (!everReceived) return 0;
  if (timeoutS == 255) return 255;
  uint32_t limit = uint32_t(timeoutS < 1 ? 1 : timeoutS) * 1000;
  uint32_t age = now - lastRxMs;
  if (age <= limit) return 255;
  uint32_t over = age - limit;
  if (over >= FADE_MS) return 0;
  return uint8_t(255 - (over * 255) / FADE_MS);
}

static void bootPattern(CRGB color) {
  fill_solid(leds, LED_COUNT, CRGB::Black);
  for (int i = 0; i < LED_COUNT && i < 8; i++) leds[i] = color;
  FastLED.show();
}

static void startNetworkServices() {
  Serial.printf("[ambisync] WiFi up: %s  rssi %d dBm\n", WiFi.localIP().toString().c_str(),
                WiFi.RSSI());
  if (MDNS.begin(MDNS_NAME)) {
    MDNS.addService("ambisync", "udp", UDP_PORT);
    Serial.printf("[ambisync] mDNS: %s.local\n", MDNS_NAME);
  } else {
    Serial.println("[ambisync] mDNS failed (use the IP instead)");
  }
  udp.begin(UDP_PORT);
  Serial.printf("[ambisync] listening on UDP %d for %d LEDs, cap %d mA, pin %d\n", UDP_PORT,
                LED_COUNT, LED_MAX_MA, LED_PIN);
  bootPattern(CRGB(0, 40, 0));  // brief green: connected
  delay(300);
  fill_solid(leds, LED_COUNT, CRGB::Black);
  FastLED.show();
}

static void checkWifi(uint32_t now) {
  if (now - lastWifiCheckMs < WIFI_RETRY_MS && netUp) return;
  lastWifiCheckMs = now;
  bool connected = WiFi.status() == WL_CONNECTED;
  if (connected && !netUp) {
    netUp = true;
    startNetworkServices();
  } else if (!connected && netUp) {
    netUp = false;
    udp.stop();
    MDNS.end();
    Serial.println("[ambisync] WiFi lost, reconnecting");
    WiFi.reconnect();
  }
}

void setup() {
  Serial.begin(115200);
  delay(50);
  FastLED.addLeds<WS2812B, LED_PIN, COLOR_ORDER>(leds, LED_COUNT);
  FastLED.setMaxPowerInVoltsAndMilliamps(5, LED_MAX_MA);
  FastLED.setBrightness(255);
  bootPattern(CRGB(0, 0, 40));  // dim blue: connecting

  WiFi.mode(WIFI_STA);
  WiFi.setHostname(MDNS_NAME);
  WiFi.setSleep(false);  // modem sleep adds 40-200 ms latency spikes
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.printf("[ambisync] connecting to %s\n", WIFI_SSID);

  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) delay(100);
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[ambisync] WiFi not up yet; will keep retrying");
    bootPattern(CRGB(40, 0, 0));  // dim red: no WiFi
  }
  checkWifi(millis());
}

void loop() {
  const uint32_t now = millis();
  checkWifi(now);

  if (netUp) {
    // Drain every queued datagram; only the newest state gets shown.
    int size;
    while ((size = udp.parsePacket()) > 0) {
      int len = udp.read(rxBuf, sizeof(rxBuf));
      if (size > int(sizeof(rxBuf)) || len <= 0 || !handlePacket(rxBuf, size_t(len))) {
        dropped++;
      } else {
        packets++;
        dirty = true;
      }
    }
  }

  // Re-read the clock: lastRxMs was just set while draining, and `now` predates it
  // (now - lastRxMs would wrap around and read as "timed out").
  const uint32_t t = millis();
  const uint8_t level = currentLevel(t);
  const bool fading = level > 0 && level < 255;
  static uint8_t lastLevel = 0;
  // Before the first packet the boot/status pattern stays on the strip.
  if (everReceived && (dirty || level != lastLevel) &&
      (!fading || dirty || t - lastShowMs >= SHOW_INTERVAL_MS)) {
    for (int i = 0; i < LED_COUNT; i++) {
      leds[i] = rxFrame[i];
      if (level < 255) leds[i].nscale8_video(level);
    }
    FastLED.show();  // power limiter applies here
    lastShowMs = t;
    lastLevel = level;
    dirty = false;
  }

  static uint32_t lastStatMs = 0;
  if (now - lastStatMs >= 10000) {
    lastStatMs = now;
    Serial.printf("[ambisync] packets %lu dropped %lu level %u\n", (unsigned long)packets,
                  (unsigned long)dropped, level);
  }
  delay(1);
}
