// HTTP API + phone UI.
//   GET /                -> Kelvin, the AC remote page (src/web/ac.html)
//   GET /state           -> AC state + status from evidence (JSON, docs/kelvin-status.md)
//   GET /set?power=1&mode=cool&temp=24&fan=auto&swing=1&timer=off&hours=2&sleep=0
//                        (any subset)
//   GET /resend          -> send the current state again, re-check the AC (JSON state)
//   GET /projector       -> projector remote page (src/web/projector.html)
//   GET /api/projector?b=ok -> one projector button
//   GET /health          -> uptime, Wi-Fi, heap, sensors, CT reading for calibration (JSON)
#pragma once

#include <WebServer.h>

#include "../ac/ac_controller.h"
#include "../ir/ir_port.h"
#include "../sensors/climate.h"
#include "../sensors/power_sense.h"
#include "../ui/status_led.h"
#include <WifiLink.h>

namespace web_api {

struct Deps {
  AcController& ac;
  IrPort& ir;
  Climate& climate;
  PowerSense& power;
  StatusLed& led;
  WifiLink& wifi;
};

// Registers routes; the server itself is started by alexa::begin().
void registerRoutes(WebServer& server, const Deps& deps);

String healthJson(const Deps& deps);

}  // namespace web_api
