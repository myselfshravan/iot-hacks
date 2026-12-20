// Host test (runs on the Mac, no board) for src/ac/verifier.*: every status rule
// in docs/kelvin-status.md as a scenario with fake sensors. Run: make test
// Not part of the sketch: arduino-cli only compiles the sketch root and src/.
#include <cstdio>
#include <cstring>

#include "verifier.h"

using S = Verifier::Status;
static int fails = 0;
#define EXPECT(cond, msg)                                         \
  do {                                                            \
    if (!(cond)) { printf("  FAIL %s (line %d)\n", msg, __LINE__); fails++; } \
  } while (0)

// Mirrors sensors/power_sense.cpp's ReactionCheck logic.
struct FakePower : ReactionCheck {
  bool enabled = true;
  int sensed = 0;  // 1 on, 0 off
  bool expected = false;
  uint32_t armedAt = 0, settle = 8000;
  bool armedFlag = false;
  bool arm(const AcExpectation& e, uint32_t now) override {
    if (!enabled) return false;
    expected = e.power; armedAt = now; armedFlag = true; return true;
  }
  Verdict verdict(uint32_t now) override {
    if (!armedFlag) return Verdict::kIdle;
    if (now - armedAt < settle) return Verdict::kPending;
    armedFlag = false;
    return (sensed == 1) == expected ? Verdict::kConfirmed : Verdict::kContradicted;
  }
  const char* name() const override { return "power"; }
  const char* contradiction() const override { return expected ? "AC seems OFF" : "AC seems ON"; }
  bool allowsResend() const override { return true; }
  int observedPower() const override { return enabled ? sensed : -1; }
};

// Mirrors sensors/climate.cpp: arms only on cooling start/stop, 3 min window.
struct FakeAir : ReactionCheck {
  bool reading = true;
  Verdict v = Verdict::kIdle;
  bool arm(const AcExpectation& e, uint32_t) override {
    if (e.airMove == 0 || !reading) { v = Verdict::kIdle; return false; }
    v = Verdict::kPending; return true;
  }
  Verdict verdict(uint32_t) override { return v; }
  const char* name() const override { return "air"; }
  const char* contradiction() const override { return "no air change in 3 min"; }
};

static void runFor(Verifier& v, uint32_t& now, uint32_t ms, int* resends = nullptr, FakePower* p = nullptr) {
  for (uint32_t t = 0; t < ms; t += 100) {
    now += 100;
    if (v.update(now)) {
      if (resends) (*resends)++;
      v.onResent(true, now);
      (void)p;
    }
  }
}

int main() {
  const AcExpectation coolOn{true, -1}, off{false, +1}, tempStep{true, 0};

  puts("echo miss -> unverified");
  { FakeAir a; Verifier v(30000); v.addCheck(&a); uint32_t now = 0;
    v.boot(off, now); v.onChange(coolOn, false, now);
    EXPECT(v.status() == S::kUnverified, "status");
    EXPECT(!strcmp(v.reason(), "IR not heard by hub"), v.reason()); }

  puts("DHT confirm -> verified");
  { FakeAir a; Verifier v(30000); v.addCheck(&a); uint32_t now = 0;
    v.boot(off, now); v.onChange(coolOn, true, now);
    EXPECT(v.status() == S::kChecking, "checking");
    runFor(v, now, 1000); EXPECT(v.status() == S::kChecking, "still checking");
    a.v = ReactionCheck::Verdict::kConfirmed; runFor(v, now, 200);
    EXPECT(v.status() == S::kVerified, "verified"); printf("  reason: %s\n", v.reason()); }

  puts("DHT timeout -> unverified, no auto resend");
  { FakeAir a; Verifier v(30000); v.addCheck(&a); uint32_t now = 0; int resends = 0;
    v.boot(off, now); v.onChange(coolOn, true, now);
    a.v = ReactionCheck::Verdict::kContradicted; runFor(v, now, 200, &resends);
    EXPECT(v.status() == S::kUnverified, "unverified");
    EXPECT(resends == 0, "no resend from DHT");
    EXPECT(!strcmp(v.reason(), "no air change in 3 min"), v.reason()); }

  puts("temp step, no power sensor -> sent");
  { FakeAir a; Verifier v(30000); v.addCheck(&a); uint32_t now = 0;
    v.boot(coolOn, now); v.onChange(tempStep, true, now);
    EXPECT(v.status() == S::kSent, "sent");
    runFor(v, now, 60000); EXPECT(v.status() == S::kSent, "stays sent"); }

  puts("no sensors at all -> sent");
  { Verifier v(30000); uint32_t now = 0; v.boot(off, now); v.onChange(coolOn, true, now);
    EXPECT(v.status() == S::kSent, "sent"); }

  puts("power agrees -> verified");
  { FakePower p; FakeAir a; Verifier v(30000); v.addCheck(&p); v.addCheck(&a); uint32_t now = 0;
    v.boot(off, now); p.sensed = 0; v.onChange(coolOn, true, now);
    p.sensed = 1; runFor(v, now, 9000);
    EXPECT(v.status() == S::kVerified, "verified early by power, DHT still pending");
    a.v = ReactionCheck::Verdict::kConfirmed; runFor(v, now, 200);
    EXPECT(v.status() == S::kVerified, "verified"); }

  puts("power disagrees -> exactly one resend -> still disagrees -> unverified");
  { FakePower p; Verifier v(30000); v.addCheck(&p); uint32_t now = 0; int resends = 0;
    v.boot(off, now); p.sensed = 0; v.onChange(coolOn, true, now);
    runFor(v, now, 9000, &resends);
    EXPECT(resends == 1, "one resend"); EXPECT(v.status() == S::kChecking, "checking after resend");
    runFor(v, now, 60000, &resends);
    EXPECT(resends == 1, "still exactly one resend");
    EXPECT(v.status() == S::kUnverified, "unverified");
    EXPECT(!strcmp(v.reason(), "AC seems OFF"), v.reason());
    puts("  ...then the AC is switched on by hand: drift agreement lifts it");
    p.sensed = 1; runFor(v, now, 31000);
    EXPECT(v.status() == S::kVerified, "verified by agreement"); }

  puts("power disagrees once, resend works -> verified");
  { FakePower p; Verifier v(30000); v.addCheck(&p); uint32_t now = 0; int resends = 0;
    v.boot(off, now); p.sensed = 0; v.onChange(coolOn, true, now);
    for (uint32_t t = 0; t < 20000; t += 100) { now += 100; if (v.update(now)) { resends++; p.sensed = 1; v.onResent(true, now); } }
    EXPECT(resends == 1, "one resend"); EXPECT(v.status() == S::kVerified, "verified"); }

  puts("drift 30 s -> unverified");
  { FakePower p; Verifier v(30000); v.addCheck(&p); uint32_t now = 0;
    v.boot(off, now); p.sensed = 0; v.onChange(coolOn, true, now);
    p.sensed = 1; runFor(v, now, 9000); EXPECT(v.status() == S::kVerified, "verified");
    p.sensed = 0;  // remote out of view turns it off
    runFor(v, now, 29000); EXPECT(v.status() == S::kVerified, "not before 30 s");
    runFor(v, now, 2000); EXPECT(v.status() == S::kUnverified, "unverified after 30 s");
    EXPECT(!strcmp(v.reason(), "AC seems OFF"), v.reason());
    p.sensed = 1; runFor(v, now, 31000); EXPECT(v.status() == S::kVerified, "back to verified"); }

  puts("boot -> unknown; power sensor settles it");
  { FakePower p; Verifier v(30000); v.addCheck(&p); uint32_t now = 0;
    p.sensed = 1; v.boot(coolOn, now);
    EXPECT(v.status() == S::kUnknown, "unknown"); EXPECT(!strcmp(v.reason(), "rebooted"), v.reason());
    runFor(v, now, 31000); EXPECT(v.status() == S::kVerified, "verified after 30 s agreement"); }

  puts("boot without power sensor stays unknown");
  { FakeAir a; Verifier v(30000); v.addCheck(&a); uint32_t now = 0; v.boot(coolOn, now);
    runFor(v, now, 120000); EXPECT(v.status() == S::kUnknown, "unknown"); }

  puts("agreement can't clear 'IR not heard'");
  { FakePower p; Verifier v(30000); v.addCheck(&p); uint32_t now = 0;
    p.sensed = 1; v.boot(coolOn, now); v.onChange(tempStep, false, now);
    runFor(v, now, 60000); EXPECT(v.status() == S::kUnverified, "stays unverified"); }

  puts("millis() wrap");
  { FakePower p; Verifier v(30000); v.addCheck(&p); uint32_t now = 0xFFFFF000u;
    v.boot(off, now); p.sensed = 0; v.onChange(coolOn, true, now);
    p.armedAt = now; p.sensed = 1; runFor(v, now, 9000); EXPECT(v.status() == S::kVerified, "verified across wrap"); }

  printf(fails ? "\n%d FAILED\n" : "\nall verifier scenarios pass\n", fails);
  return fails ? 1 : 0;
}
