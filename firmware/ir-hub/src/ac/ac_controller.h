// Owns the AC's state and every path that changes it: app/Alexa/serial
// commands (sent over IR with echo check + retry) and the physical remote
// (decoded from the receiver). Persists the state across reboots, and asks
// the verifier whether the AC really followed (docs/kelvin-status.md).
#pragma once

#include <Arduino.h>
#include <Preferences.h>

#include "../ir/ir_port.h"
#include "../sensors/climate.h"
#include "../sensors/power_sense.h"
#include "../ui/status_led.h"
#include "verifier.h"
#include "wavess.h"

class AcController {
 public:
  using ChangeListener = void (*)(const wavess::State&);

  AcController(IrPort& ir, Climate& climate, PowerSense& power, StatusLed& led);

  void begin();  // restores the last state from flash; status "unknown"
  void onChange(ChangeListener fn) { listener_ = fn; }

  // Call every loop: runs the verifier and its one automatic resend.
  void update();

  // Sends `next` to the AC. `source` is "app", "alexa", "serial"...
  void command(const wavess::State& next, const char* source);

  // Sends the current state again (WAVESS frames carry the full state, so
  // this is safe to repeat) and re-checks the AC's reaction.
  void resend(const char* source);

  // Feed every received IR frame; adopts it if it's the physical remote.
  void onIrFrame(const decode_results& frame);

  const wavess::State& state() const { return state_; }
  Verifier::Status status() const { return verifier_.status(); }
  String json() const;

  // Parses one "key=value" field (power, mode, temp, fan, swing, timer,
  // hours, sleep) into `s`.
  static bool applyField(wavess::State& s, const String& key, const String& value);

 private:
  bool transmit(const wavess::State& s);
  void adopt(const wavess::State& next, const char* source, bool irHeard);
  bool waitForEcho(uint64_t bits);
  int expectedAirMove(const wavess::State& before) const;

  IrPort& ir_;
  Climate& climate_;
  PowerSense& power_;
  StatusLed& led_;
  Preferences prefs_;
  ChangeListener listener_ = nullptr;
  Verifier verifier_;

  wavess::State state_;     // what we believe the AC is doing (NVS "ac")
  wavess::State cmd_;       // last state the hub transmitted (NVS "cmd")
  AcExpectation lastExpect_ = {false, 0};
  const char* source_ = "boot";
  uint32_t seq_ = 0;      // bumps on every change
  uint32_t resends_ = 0;  // manual + automatic resends since boot
  int echo_ = -1;         // -1 n/a, 0 not heard, 1 heard
};
