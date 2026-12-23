#include "power_sense.h"

PowerSense::PowerSense(uint8_t pin, uint16_t onMvPp, uint16_t hysteresisMv, uint32_t settleMs)
    : pin_(pin), onMvPp_(onMvPp), hysteresisMv_(hysteresisMv), settleMs_(settleMs) {}

void PowerSense::begin() {
  if (!enabled()) return;
  pinMode(pin_, INPUT);  // default attenuation (11 dB) reads 0..~3.1 V
}

// Peak-to-peak voltage over two mains cycles: the CT's AC swing around the
// ~1.65 V bias. Blocks ~40 ms once a second; IR capture runs on an interrupt.
void PowerSense::update() {
  if (!enabled()) return;
  uint32_t now = millis();
  if (on_ >= 0 && now - lastSampleMs_ < kSampleEveryMs) return;
  lastSampleMs_ = now;

  int lo = 100000, hi = 0;  // mV
  for (uint32_t start = millis(); millis() - start < kWindowMs;) {
    int mv = analogReadMilliVolts(pin_);
    if (mv < lo) lo = mv;
    if (mv > hi) hi = mv;
  }
  mvPp_ = hi - lo;
  if (mvPp_ >= onMvPp_) on_ = 1;
  else if (mvPp_ + hysteresisMv_ < onMvPp_) on_ = 0;
  else if (on_ < 0) on_ = 0;  // first sample inside the band: call it off
}

bool PowerSense::arm(const AcExpectation& e, uint32_t nowMs) {
  armed_ = enabled() && on_ >= 0;
  expected_ = e.power;
  armedAtMs_ = nowMs;
  return armed_;
}

ReactionCheck::Verdict PowerSense::verdict(uint32_t nowMs) {
  if (!armed_) return Verdict::kIdle;
  if (nowMs - armedAtMs_ < settleMs_) return Verdict::kPending;
  armed_ = false;
  return (on_ == 1) == expected_ ? Verdict::kConfirmed : Verdict::kContradicted;
}
