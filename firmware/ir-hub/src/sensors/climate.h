// DHT air sensor + "did the AC actually react?" confirmation.
//
// Place the sensor in the FCU's outlet airflow. After a power/mode change the
// outlet air moves several degrees within ~1-2 min: cooling on -> drops,
// AC off -> rises back toward room temperature. If the expected move happens
// within kWindowMs the command is "confirmed", otherwise "unconfirmed".
// With the sensor elsewhere (or absent) it just reports room readings.
// It is one of the verifier's ReactionChecks (the slow one: never resends).
#pragma once

#include <Arduino.h>
#include <DHT.h>

#include "../ac/reaction_check.h"

class Climate : public ReactionCheck {
 public:
  enum class Confirm { kNone, kPending, kConfirmed, kUnconfirmed };

  // White module = DHT22 (blue would be DHT11).
  static constexpr uint8_t kType = DHT22;
  static constexpr float kReactionC = 1.5;       // movement that counts as a reaction
  static constexpr uint32_t kWindowMs = 180000;  // how long to wait for it
  static constexpr uint32_t kReadEveryMs = 5000;

  Climate(uint8_t dataPin, uint8_t powerPin);

  void begin();
  void update();  // call every loop; reads every kReadEveryMs

  // direction: -1 air should get colder, +1 warmer, 0 nothing to confirm.
  void expect(int direction);

  // ReactionCheck: judges cooling start/stop from the outlet air.
  bool arm(const AcExpectation& e, uint32_t nowMs) override;
  Verdict verdict(uint32_t nowMs) override;
  const char* name() const override { return "air"; }
  const char* contradiction() const override { return "no air change in 3 min"; }

  bool ok() const { return !isnan(tempC_); }
  float tempC() const { return tempC_; }
  float humidity() const { return humidity_; }
  Confirm confirm() const { return confirm_; }
  static const char* confirmName(Confirm c);

 private:
  uint8_t powerPin_;
  DHT dht_;
  float tempC_ = NAN, humidity_ = NAN, baselineC_ = NAN;
  int direction_ = 0;
  uint8_t badReads_ = 0;
  uint32_t lastReadMs_ = 0, expectSinceMs_ = 0;
  Confirm confirm_ = Confirm::kNone;
};
