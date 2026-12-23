// Turns delivery evidence into one honest status for the page and /state.
//
//   unknown     rebooted, no evidence yet (the AC may have changed meanwhile)
//   sent        IR delivered (hub heard its own frame) but no sensor can judge
//               this change
//   checking    a sensor is watching for the AC's reaction
//   verified    a sensor saw the AC react as expected (or, between commands,
//               the power sensor agrees with the state)
//   unverified  IR not heard, a sensor saw no reaction, or the power sensor
//               disagrees with the state
//
// Pure logic: time is passed in and sensors sit behind ReactionCheck, so it
// runs on a PC as well as the ESP32. Rules: docs/kelvin-status.md.
#pragma once

#include <stdint.h>

#include "reaction_check.h"

class Verifier {
 public:
  enum class Status : uint8_t { kUnknown, kSent, kChecking, kVerified, kUnverified };
  static constexpr int kMaxChecks = 4;

  // driftMs: how long the power sensor must disagree (or agree) between
  // commands before the status follows it.
  explicit Verifier(uint32_t driftMs) : driftMs_(driftMs) {}

  void addCheck(ReactionCheck* c);

  // After a reboot: unknown until evidence arrives. `e` is the restored state.
  void boot(const AcExpectation& e, uint32_t nowMs);

  // A new state was sent (irHeard = our receiver heard the frame) or adopted
  // from the physical remote (irHeard = true: we decoded it).
  void onChange(const AcExpectation& e, bool irHeard, uint32_t nowMs);

  // Call every loop. Returns true once per change when a fast check says the
  // AC ignored it: the caller should resend the same state, then call onResent().
  bool update(uint32_t nowMs);
  void onResent(bool irHeard, uint32_t nowMs);

  Status status() const { return status_; }
  const char* reason() const { return reason_; }
  static const char* name(Status s);

 private:
  void arm(uint32_t nowMs);
  void disarm();
  void set(Status s, const char* reason, bool fromPower = false);
  void checkDrift(uint32_t nowMs);

  const uint32_t driftMs_;
  ReactionCheck* checks_[kMaxChecks] = {};
  bool armed_[kMaxChecks] = {};
  int count_ = 0;

  AcExpectation expect_ = {false, 0};
  Status status_ = Status::kUnknown;
  const char* reason_ = "rebooted";
  char reasonBuf_[40] = {};
  bool resent_ = false;        // the one automatic resend for this change is used
  bool anyConfirmed_ = false;  // some check confirmed this change

  // Drift watch (between commands, power sensor only).
  int lastObserved_ = -1;
  uint32_t observedSinceMs_ = 0;
  bool fromPower_ = false;  // current status rests on power evidence (drift may overturn it)
};
