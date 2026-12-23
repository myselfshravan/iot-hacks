// A sensor that can tell whether the AC really did what we asked.
//
// After each change the verifier arms every check that can judge it, then
// polls verdict() until each one confirms or contradicts. Implementations:
//   sensors/climate.*      DHT in the outlet air (slow: ~1-3 min, cooling on/off only)
//   sensors/power_sense.*  CT clamp on the AC supply (fast: seconds, every on/off)
// Pure interface, no Arduino types, so the verifier can be tested on a PC.
#pragma once

#include <stdint.h>

// What a change should do to the AC, as far as a sensor can see.
struct AcExpectation {
  bool power;   // AC on after the change?
  int airMove;  // outlet air: -1 colder, +1 warmer, 0 no clear signal
};

class ReactionCheck {
 public:
  enum class Verdict : uint8_t { kIdle, kPending, kConfirmed, kContradicted };

  virtual ~ReactionCheck() = default;

  // Starts judging this change. False if the check can't judge it (sensor
  // absent or not reading, or nothing it can observe changes).
  virtual bool arm(const AcExpectation& e, uint32_t nowMs) = 0;
  virtual Verdict verdict(uint32_t nowMs) = 0;
  virtual const char* name() const = 0;          // "power", "air"
  virtual const char* contradiction() const = 0; // shown when contradicted: "AC seems OFF"

  // Fast checks may trigger one automatic resend; slow ones never do (an AC
  // that changes by itself minutes after a tap would surprise the user).
  virtual bool allowsResend() const { return false; }

  // Live on/off reading between commands: 1 on, 0 off, -1 can't tell.
  virtual int observedPower() const { return -1; }
};
