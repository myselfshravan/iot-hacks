// IR hub (ESP32 #1): replicates IR remotes over Wi-Fi.
//   Kelvin    the WAVESS AC remote (main job): http://irhub.local, Alexa "Room AC"
//   Projector side extra on the same IR LED:   http://irhub.local/projector
//
// Kelvin builds WAVESS frames from a state model, checks that the hub's own
// receiver heard each one (resending if not), follows the physical remote, and
// reports a status from real evidence: a DHT in the outlet air and an optional
// CT clamp on the AC supply (docs/kelvin-status.md).
//
// Code map (src/; Wi-Fi comes from the shared libraries/WifiLink):
//   config.h               pins and tunables
//   ac/wavess.*            WAVESS protocol (captures/wavess-protocol.md)
//   ac/ac_controller.*     AC state, send + echo/retry, remote tracking, persistence, resend
//   ac/verifier.*          status from evidence: unknown/sent/checking/verified/unverified
//   ac/reaction_check.h    interface every "did the AC react?" sensor implements
//   ir/ir_port.*           IR LED + receiver hardware
//   projector/projector.*  projector NEC codes
//   sensors/climate.*      DHT readings + reaction confirmation (slow check)
//   sensors/power_sense.*  optional CT clamp: AC on/off (fast check, off by default)
//   ui/status_led.h        blue LED: solid online, slow blink offline, flicker sending
//   net/web_api.*          HTTP routes
//   net/alexa_bridge.*     Alexa (Hue emulation)
//   web/*.html             phone UI + projector page (embedded as *_html.h by tools/embed_web.py)
//   serial_console.*       USB serial commands
//
// Wi-Fi credentials: secrets.h (copy secrets.example.h). Wiring: docs/wiring.md.

#include <ESPmDNS.h>
#include <WiFi.h>
#include <esp_task_wdt.h>

#include "secrets.h"
#include "src/ac/ac_controller.h"
#include "src/config.h"
#include "src/ir/ir_port.h"
#include "src/net/alexa_bridge.h"
#include "src/net/web_api.h"
#include <WifiLink.h>
#include "src/sensors/climate.h"
#include "src/sensors/power_sense.h"
#include "src/serial_console.h"
#include "src/ui/status_led.h"

IrPort ir(config::kIrSendPin, config::kIrRecvPin, config::kIrRecvPowerPin);
Climate climate(config::kDhtPin, config::kDhtPowerPin);
PowerSense power(config::kPowerSensePin, config::kPowerOnMvPp, config::kPowerHysteresisMv,
                 config::kPowerSettleMs);
StatusLed led(config::kStatusLedPin);
AcController ac(ir, climate, power, led);
WifiLink wifi;
WebServer server(80);
web_api::Deps deps{ac, ir, climate, power, led, wifi};
bool servicesUp = false;

// secrets.h lists one or more networks; Kelvin joins whichever is in range.
#ifdef WIFI_NETWORKS
const WifiLink::Network kNetworks[] = WIFI_NETWORKS;
#else
const WifiLink::Network kNetworks[] = {{WIFI_SSID, WIFI_PASSWORD}};
#endif

void startServices() {
  if (MDNS.begin(config::kHostname)) MDNS.addService("http", "tcp", 80);
  web_api::registerRoutes(server, deps);
  alexa::begin(server, ac, config::kAlexaName);
  servicesUp = true;
  Serial.printf("READY  http://%s.local  or  http://%s\n", config::kHostname,
                WiFi.localIP().toString().c_str());
}

void startWatchdog() {
  esp_task_wdt_config_t cfg = {
      .timeout_ms = config::kWatchdogMs, .idle_core_mask = 0, .trigger_panic = true};
  if (esp_task_wdt_reconfigure(&cfg) != ESP_OK) esp_task_wdt_init(&cfg);
  esp_task_wdt_add(nullptr);
}

void setup() {
  Serial.begin(115200);
  Serial.printf("\nIR hub boot (reset reason %d)\n", (int)esp_reset_reason());
  led.begin();
  ir.begin();
  climate.begin();
  power.begin();
  ac.begin();
  ac.onChange(alexa::reflect);
  serial_console::begin(ac, [] { return web_api::healthJson(deps); });
  wifi.begin(config::kHostname, kNetworks, sizeof(kNetworks) / sizeof(kNetworks[0]));
  wifi.onFirstConnect(startServices);
  startWatchdog();
}

void loop() {
  esp_task_wdt_reset();
  wifi.update();
  if (servicesUp) alexa::loop();
  serial_console::update();
  if (ir.receive()) ac.onIrFrame(ir.frame());
  climate.update();
  power.update();
  ac.update();  // status from sensors; may resend once if the AC ignored a command
  led.update(wifi.online());
}
