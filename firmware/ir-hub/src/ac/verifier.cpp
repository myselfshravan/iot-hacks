#include "verifier.h"

#include <stdio.h>

const char* Verifier::name(Status s) {
  switch (s) {
    case Status::kSent: return "sent";
    case Status::kChecking: return "checking";
    case Status::kVerified: return "verified";
    case Status::kUnverified: return "unverified";
    default: return "unknown";
  }
}

void Verifier::addCheck(ReactionCheck* c) {
  if (c && count_ < kMaxChecks) checks_[count_++] = c;
}

void Verifier::boot(const AcExpectation& e, uint32_t nowMs) {
  expect_ = e;
  disarm();
  lastObserved_ = -1;
  observedSinceMs_ = nowMs;
  set(Status::kUnknown, "rebooted");
}

void Verifier::onChange(const AcExpectation& e, bool irHeard, uint32_t nowMs) {
  expect_ = e;
  resent_ = false;
  if (!irHeard) {
    disarm();
    set(Status::kUnverified, "IR not heard by hub");
    return;
  }
  arm(nowMs);
}

void Verifier::onResent(bool irHeard, uint32_t nowMs) {
  if (!irHeard) {
    disarm();
    set(Status::kUnverified, "IR not heard by hub");
    return;
  }
  arm(nowMs);
}

void Verifier::arm(uint32_t nowMs) {
  anyConfirmed_ = false;
  bool any = false;
  for (int i = 0; i < count_; i++) {
    armed_[i] = checks_[i]->arm(expect_, nowMs);
    any = any || armed_[i];
  }
  if (any) set(Status::kChecking, resent_ ? "resent, watching the AC" : "watching the AC");
  else set(Status::kSent, "no sensor can confirm this change");
}

void Verifier::disarm() {
  for (int i = 0; i < count_; i++) armed_[i] = false;
  anyConfirmed_ = false;
}

void Verifier::set(Status s, const char* reason, bool fromPower) {
  status_ = s;
  reason_ = reason;
  fromPower_ = fromPower;
}

bool Verifier::update(uint32_t nowMs) {
  bool anyArmed = false, pending = false;
  for (int i = 0; i < count_; i++) {
    if (!armed_[i]) continue;
    anyArmed = true;
    ReactionCheck* c = checks_[i];
    switch (c->verdict(nowMs)) {
      case ReactionCheck::Verdict::kPending:
        pending = true;
        break;
      case ReactionCheck::Verdict::kConfirmed:
        armed_[i] = false;
        if (!anyConfirmed_) {
          snprintf(reasonBuf_, sizeof(reasonBuf_), "AC reacted (%s sensor)", c->name());
          anyConfirmed_ = true;
        }
        break;
      case ReactionCheck::Verdict::kContradicted:
        armed_[i] = false;
        if (c->allowsResend() && !resent_) {
          resent_ = true;
          set(Status::kChecking, "AC didn't react, resending");
          return true;
        }
        disarm();
        // Only fast checks resend, and the fast check is the power sensor.
        set(Status::kUnverified, c->contradiction(), c->allowsResend());
        return false;
      default:  // kIdle: the sensor stopped reading
        armed_[i] = false;
        break;
    }
  }

  if (anyArmed) {
    if (anyConfirmed_) set(Status::kVerified, reasonBuf_);
    else if (!pending) set(Status::kSent, "sensor stopped reading");
    if (pending) return false;  // keep watching (a later contradiction still counts)
  }
  checkDrift(nowMs);
  return false;
}

// Between commands: follow the power sensor once it has held steady for driftMs_.
// Catches the physical remote out of the hub's view, the AC's own timer, a power cut.
void Verifier::checkDrift(uint32_t nowMs) {
  int seen = -1;
  for (int i = 0; i < count_ && seen < 0; i++) seen = checks_[i]->observedPower();
  if (seen != lastObserved_) {
    lastObserved_ = seen;
    observedSinceMs_ = nowMs;
    return;
  }
  if (seen < 0 || nowMs - observedSinceMs_ < driftMs_) return;

  bool agrees = (seen == 1) == expect_.power;
  if (!agrees) {
    if (status_ != Status::kUnverified || !fromPower_)
      set(Status::kUnverified, seen ? "AC seems ON" : "AC seems OFF", true);
    return;
  }
  // Agreement can lift "unknown", "sent" or a power-based "unverified"; it
  // can't clear "IR not heard" or a missed air reaction (a setpoint change
  // isn't visible in on/off).
  bool liftable = status_ == Status::kUnknown || status_ == Status::kSent ||
                  (status_ == Status::kUnverified && fromPower_);
  if (liftable) set(Status::kVerified, "power sensor agrees", true);
}
