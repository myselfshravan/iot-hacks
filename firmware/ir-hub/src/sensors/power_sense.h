// Optional AC power sensor: a split-core current transformer (CT) clamped on
// ONE wire of the AC's supply, read by an ADC1 pin. Tells on from off within
// seconds for every mode, including changes the hub never sees (the physical
// remote out of view, the AC's own timer, a power cut).
//
// Hypothesis, not fitted yet: SCT-013-005 (5 A -> 1 V AC), biased to ~1.65 V
// by 2x100k + 10 uF. Circuit, safety and calibration: docs/kelvin-status.md.
// Inactive (never touches a pin) unless constructed with a real pin.
#pragma once

#include <Arduino.h>

#include "../ac/reaction_check.h"

class PowerSense : public ReactionCheck {
 public:
  static constexpr uint8_t kNoPin = 0xFF;
  static constexpr uint32_t kSampleEveryMs = 1000;
  static constexpr uint32_t kWindowMs = 40;  // two mains cycles at 50 Hz

  PowerSense(uint8_t pin, uint16_t onMvPp, uint16_t hysteresisMv, uint32_t settleMs);

  void begin();
  void update();  // call every loop; samples every kSampleEveryMs

  bool enabled() const { return pin_ != kNoPin; }
  int mvPeakToPeak() const { return mvPp_; }  // -1 before the first sample

  // ReactionCheck
  bool arm(const AcExpectation& e, uint32_t nowMs) override;
  Verdict verdict(uint32_t nowMs) override;
  const char* name() const override { return "power"; }
  const char* contradiction() const override { return expected_ ? "AC seems OFF" : "AC seems ON"; }
  bool allowsResend() const override { return true; }
  int observedPower() const override { return enabled() ? on_ : -1; }

 private:
  const uint8_t pin_;
  const uint16_t onMvPp_, hysteresisMv_;
  const uint32_t settleMs_;
  int mvPp_ = -1;
  int on_ = -1;  // 1 on, 0 off, -1 not sampled yet
  uint32_t lastSampleMs_ = 0;
  bool armed_ = false, expected_ = false;
  uint32_t armedAtMs_ = 0;
};
