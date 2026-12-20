#include "ac_controller.h"

#include <WiFi.h>

#include "../config.h"

namespace {

bool parseBool(const String& v) { return v == "1" || v == "on" || v == "true"; }

int indexOf(const char* const* list, int n, const String& v) {
  for (int i = 0; i < n; i++)
    if (v.equalsIgnoreCase(list[i])) return i;
  return -1;
}

bool isCooling(const wavess::State& s) {
  return s.power && (s.mode == wavess::kModeCool || s.mode == wavess::kModeDry);
}

String jsonNumber(float v) { return isnan(v) ? "null" : String(v, 1); }

}  // namespace

AcController::AcController(IrPort& ir, Climate& climate, PowerSense& power, StatusLed& led)
    : ir_(ir), climate_(climate), power_(power), led_(led), verifier_(config::kPowerDriftMs) {}

void AcController::begin() {
  prefs_.begin("kelvin");
  if (prefs_.getBytesLength("ac") == sizeof(state_))
    prefs_.getBytes("ac", &state_, sizeof(state_));
  cmd_ = state_;  // boards from before the "cmd" key: assume the state was sent
  if (prefs_.getBytesLength("cmd") == sizeof(cmd_))
    prefs_.getBytes("cmd", &cmd_, sizeof(cmd_));

  verifier_.addCheck(&power_);    // fast: seconds, every on/off, may resend once
  verifier_.addCheck(&climate_);  // slow: minutes, cooling start/stop only
  lastExpect_ = {state_.power, 0};
  verifier_.boot(lastExpect_, millis());
}

void AcController::update() {
  if (!verifier_.update(millis())) return;
  Serial.printf("AC ignored the last command (%s): resending once\n", verifier_.reason());
  bool heard = transmit(state_);
  echo_ = heard;
  resends_++;
  verifier_.onResent(heard, millis());
  Serial.println(json());
}

void AcController::command(const wavess::State& next, const char* source) {
  bool heard = transmit(next);
  echo_ = heard;
  adopt(next, source, heard);
}

void AcController::resend(const char* source) {
  // After a miss the change is still owed, so expect the same air move again;
  // otherwise the AC is probably already there and only power can be judged.
  bool retry = verifier_.status() == Verifier::Status::kUnverified;
  lastExpect_ = {state_.power, retry ? lastExpect_.airMove : 0};
  Serial.printf("Resend (%s)\n", source);
  bool heard = transmit(state_);
  echo_ = heard;
  resends_++;
  climate_.expect(0);  // drop any stale air check; the verifier re-arms below
  verifier_.onChange(lastExpect_, heard, millis());
  Serial.println(json());
}

// Sends one state with echo check + retry. True if our receiver heard it.
bool AcController::transmit(const wavess::State& s) {
  uint64_t bits = wavess::encode(s);
  led_.flashTx();
  bool heard = false;
  for (int attempt = 1; attempt <= config::kMaxSendAttempts && !heard; attempt++) {
    wavess::send(ir_.tx(), bits);
    heard = waitForEcho(bits);
    Serial.printf("TX #%d 0x%010llX echo=%s\n", attempt, bits, heard ? "yes" : "no");
  }
  if (s != cmd_) {
    cmd_ = s;
    prefs_.putBytes("cmd", &cmd_, sizeof(cmd_));
  }
  return heard;
}

void AcController::onIrFrame(const decode_results& frame) {
  uint64_t bits;
  wavess::State seen = state_;
  if (!wavess::fromRaw(frame, &bits)) return;
  // Log every WAVESS-shaped frame, so unknown buttons (timer, sleep...) can be
  // captured and decoded from the serial log.
  bool known = wavess::decode(bits, &seen);
  Serial.printf("RX 0x%010llX%s\n", bits, known ? "" : " (unknown layout)");
  if (!known || seen == state_) return;  // unknown, our own echo, or a repeat
  echo_ = -1;
  adopt(seen, "remote", true);  // we decoded it, so the AC's receiver got it too (likely)
}

void AcController::adopt(const wavess::State& next, const char* source, bool irHeard) {
  wavess::State before = state_;
  state_ = next;
  source_ = source;
  seq_++;
  lastExpect_ = {state_.power, expectedAirMove(before)};
  climate_.expect(0);  // the verifier arms the checks that apply to this change
  verifier_.onChange(lastExpect_, irHeard, millis());
  prefs_.putBytes("ac", &state_, sizeof(state_));
  if (listener_) listener_(state_);
  Serial.println(json());
}

// Our own receiver sits next to the LED, so it hears every frame we send.
bool AcController::waitForEcho(uint64_t bits) {
  uint32_t start = millis();
  while (millis() - start < config::kEchoWaitMs) {
    uint64_t got;
    if (ir_.receive()) {
      const decode_results& f = ir_.frame();
      if (wavess::fromRaw(f, &got) && got == bits) return true;
      Serial.printf("  echo mismatch: rawlen=%u hdr=%u/%u us\n", f.rawlen,
                    f.rawbuf[1] * kRawTick, f.rawbuf[2] * kRawTick);
    }
    delay(5);
  }
  return false;
}

// Which way the outlet air should move: -1 colder, +1 warmer, 0 no clear signal.
int AcController::expectedAirMove(const wavess::State& before) const {
  if (!isCooling(before) && isCooling(state_)) return -1;
  if (isCooling(before) && !isCooling(state_)) return +1;
  return 0;
}

String AcController::json() const {
  using namespace wavess;
  String j = "{";
  j += "\"power\":" + String(state_.power ? "true" : "false");
  j += ",\"mode\":\"" + String(kModes[state_.mode]) + "\"";
  j += ",\"temp\":" + String(state_.temp);
  j += ",\"fan\":\"" + String(kFans[state_.fan]) + "\"";
  j += ",\"swing\":" + String(state_.swing ? "true" : "false");
  j += ",\"timer\":\"" + String(kTimers[state_.timer]) + "\"";
  j += ",\"hours\":" + String(state_.timerHours);
  j += ",\"sleep\":" + String(state_.sleep ? "true" : "false");
  j += ",\"source\":\"" + String(source_) + "\"";
  j += ",\"seq\":" + String(seq_);
  j += ",\"echo_ok\":" + String(echo_ < 0 ? "null" : echo_ ? "true" : "false");
  j += ",\"confirm\":\"" + String(Climate::confirmName(climate_.confirm())) + "\"";
  // The one field to read: what the evidence says (docs/kelvin-status.md).
  j += ",\"status\":\"" + String(Verifier::name(verifier_.status())) + "\"";
  j += ",\"status_reason\":\"" + String(verifier_.reason()) + "\"";
  int sensed = power_.observedPower();
  j += ",\"power_sensed\":" + String(sensed < 0 ? "null" : sensed ? "true" : "false");
  j += ",\"cmd_same\":" + String(cmd_ == state_ ? "true" : "false");  // false: remote changed it since
  j += ",\"resends\":" + String(resends_);
  j += ",\"air_c\":" + jsonNumber(climate_.tempC());
  j += ",\"air_rh\":" + jsonNumber(climate_.humidity());
  j += ",\"rssi\":" + String(WiFi.RSSI());
  return j + "}";
}

bool AcController::applyField(wavess::State& s, const String& key, const String& value) {
  using namespace wavess;
  if (key == "power") {
    s.power = parseBool(value);
  } else if (key == "swing") {
    s.swing = parseBool(value);
  } else if (key == "timer") {
    int i = indexOf(kTimers, kTimerCount, value);
    if (i < 0) return false;
    s.timer = i;
    if (s.timer != kTimerNone) s.sleep = false;
  } else if (key == "sleep") {
    s.sleep = parseBool(value);
    if (s.sleep) s.timer = kTimerNone;
  } else if (key == "hours") {
    int h = value.toInt();
    if (h < kMinTimerHours || h > kMaxTimerHours) return false;
    s.timerHours = h;
  } else if (key == "temp") {
    int t = value.toInt();
    if (t < kMinTemp || t > kMaxTemp) return false;
    s.temp = t;
  } else if (key == "mode") {
    int i = indexOf(kModes, kModeCount, value);
    if (i < 0) return false;
    s.mode = i;
  } else if (key == "fan") {
    int i = indexOf(kFans, kFanCount, value);
    if (i < 0) return false;
    s.fan = i;
  } else {
    return false;
  }
  return true;
}
