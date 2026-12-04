// Servo Sweep behaviour: move a servo arm through 0 -> 90 -> 180 -> 90 degrees.
//
// Pure C++ (no Arduino calls) so the SensorKit virtual rig can run it unchanged.
//   SK_MODE_TEST: a = number of sweeps (1..MAX_SWEEPS)
// Channel 0 carries the servo pulse width in microseconds (0 = no pulse).
#ifndef APP_LOGIC_H
#define APP_LOGIC_H

#include "app_config.h"
#include "sk_hal.h"

#define CH_SERVO 0

namespace servo {

static const int kSweep[] = {0, 90, 180, 90};
static const int kSteps = sizeof(kSweep) / sizeof(kSweep[0]);

static bool running = false;
static int step = 0;
static int stepsLeft = 0;
static unsigned long stepStart = 0;
static const char* stateName = "IDLE";

static int pulseFor(int degrees) {
  if (degrees < 0) degrees = 0;
  if (degrees > 180) degrees = 180;
  return SERVO_MIN_US + (long)(SERVO_MAX_US - SERVO_MIN_US) * degrees / 180;
}

static void moveTo(int degrees, unsigned long now_ms) {
  sk_output(CH_SERVO, pulseFor(degrees));
  sk_log("TARGET", degrees);
  stepStart = now_ms;
}

}  // namespace servo

void app_setup() {
  sk_output(CH_SERVO, servo::pulseFor(REST_DEG));
  servo::running = false;
  servo::stateName = "IDLE";
}

bool app_run(int mode, long a, long b, long c, unsigned long now_ms) {
  (void)b;
  (void)c;
  if (mode != SK_MODE_TEST || servo::running) return false;
  if (a < 1 || a > MAX_SWEEPS) return false;
  servo::running = true;
  servo::step = 0;
  servo::stepsLeft = (int)a * servo::kSteps;
  servo::stateName = "SWEEPING";
  servo::moveTo(servo::kSweep[0], now_ms);
  return true;
}

void app_loop(unsigned long now_ms) {
  if (!servo::running) return;
  if (now_ms - servo::stepStart < STEP_MS) return;
  servo::stepsLeft--;
  if (servo::stepsLeft <= 0) {
    servo::running = false;
    servo::stateName = "DONE";
    sk_log("DONE", 0);
    return;
  }
  servo::step = (servo::step + 1) % servo::kSteps;
  servo::moveTo(servo::kSweep[servo::step], now_ms);
}

void app_stop(unsigned long now_ms) {
  (void)now_ms;
  // Safe state for a servo: hold the last commanded angle (keep the pulse) so the arm does not drop.
  if (servo::running) {
    servo::running = false;
    servo::stateName = "STOPPED";
    sk_log("STOPPED", 0);
  }
}

bool app_busy() { return servo::running; }

const char* app_state() { return servo::stateName; }

#endif
