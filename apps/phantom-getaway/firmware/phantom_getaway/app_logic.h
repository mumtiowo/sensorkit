// Phantom Getaway behaviour: drive straight for a requested distance and stop.
//
// Pure C++ (no Arduino calls) so the SensorKit virtual rig can run it unchanged.
//   SK_MODE_TEST:      a = distance in cm
//   SK_MODE_CALIBRATE: a = left PWM, b = right PWM, c = duration in ms
#ifndef APP_LOGIC_H
#define APP_LOGIC_H

#include "app_config.h"
#include "sk_hal.h"

#define CH_LEFT_MOTOR 0
#define CH_RIGHT_MOTOR 1

namespace car {

enum State { IDLE, DRIVING, CALIBRATING, ARRIVED, STOPPED };

static State state = IDLE;
static unsigned long driveStart = 0;
static unsigned long driveMs = 0;
static bool kicking = false;

static int clampPwm(long value) {
  if (value < -255) return -255;
  if (value > 255) return 255;
  return (int)value;
}

static void setMotors(int left, int right) {
  sk_output(CH_LEFT_MOTOR, left);
  sk_output(CH_RIGHT_MOTOR, right);
}

static bool moving() { return state == DRIVING || state == CALIBRATING; }

}  // namespace car

void app_setup() {
  car::setMotors(0, 0);
  car::state = car::IDLE;
}

bool app_run(int mode, long a, long b, long c, unsigned long now_ms) {
  if (car::moving()) return false;

  if (mode == SK_MODE_TEST) {
    if (a <= 0 || a > 300) return false;
    unsigned long ms = (unsigned long)((float)a / CM_PER_SECOND * 1000.0f) + START_COMP_MS;
    if (ms > MAX_DRIVE_MS) ms = MAX_DRIVE_MS;
    car::driveMs = ms;
    car::driveStart = now_ms;
    car::state = car::DRIVING;
    sk_log("DRIVE_START", a);
    // runs 3b61/6764/d083: equal start for both wheels, then cruise PWMs (see KICK_MS).
    car::kicking = KICK_MS > 0;
    if (car::kicking) {
      car::setMotors(KICK_PWM, KICK_PWM);
    } else {
      car::setMotors(LEFT_PWM, RIGHT_PWM);
    }
    return true;
  }

  if (mode == SK_MODE_CALIBRATE) {
    if (c <= 0 || c > MAX_DRIVE_MS) return false;
    car::driveMs = (unsigned long)c;
    car::driveStart = now_ms;
    car::state = car::CALIBRATING;
    sk_log("CAL_START", c);
    car::setMotors(car::clampPwm(a), car::clampPwm(b));
    return true;
  }

  return false;
}

void app_loop(unsigned long now_ms) {
  if (!car::moving()) return;
  unsigned long elapsed = now_ms - car::driveStart;
  if (elapsed < car::driveMs) {
    if (car::kicking && elapsed >= KICK_MS) {
      car::kicking = false;
      sk_log("KICK_DONE", (long)elapsed);
      car::setMotors(LEFT_PWM, RIGHT_PWM);
    }
    return;
  }
  car::kicking = false;
  car::setMotors(0, 0);
  sk_log(car::state == car::DRIVING ? "ARRIVED" : "CAL_DONE", (long)(now_ms - car::driveStart));
  car::state = car::ARRIVED;
}

void app_stop(unsigned long now_ms) {
  car::kicking = false;
  car::setMotors(0, 0);
  if (car::moving()) {
    car::state = car::STOPPED;
    sk_log("STOPPED", (long)(now_ms - car::driveStart));
  }
}

bool app_busy() { return car::moving(); }

const char* app_state() {
  switch (car::state) {
    case car::DRIVING: return "DRIVING";
    case car::CALIBRATING: return "CALIBRATING";
    case car::ARRIVED: return "ARRIVED";
    case car::STOPPED: return "STOPPED";
    default: return "IDLE";
  }
}

#endif
