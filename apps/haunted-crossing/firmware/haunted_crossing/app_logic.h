// Haunted Crossing behaviour: a traffic light that runs green -> yellow -> red.
//
// Pure C++ (no Arduino calls) so the SensorKit virtual rig can run it unchanged.
//   SK_MODE_TEST: a = number of cycles (1..MAX_CYCLES)
#ifndef APP_LOGIC_H
#define APP_LOGIC_H

#include "app_config.h"
#include "sk_hal.h"

#define CH_RED 0
#define CH_YELLOW 1
#define CH_GREEN 2

namespace lights {

enum Phase { OFF = -1, GREEN = 0, YELLOW = 1, RED = 2 };

static int phase = OFF;
static int cyclesLeft = 0;
static unsigned long phaseStart = 0;
static bool running = false;
static const char* stateName = "IDLE";

static void setLight(uint8_t channel, bool on) {
  // Electrical level written to the pin.
  int level = on ? 1 : 0;
  if (LED_ACTIVE_LOW) level = 1 - level;
  sk_output(channel, level);
}

static void show(int p) {
  setLight(CH_GREEN, p == GREEN);
  setLight(CH_YELLOW, p == YELLOW);
  setLight(CH_RED, p == RED);
}

static unsigned long durationOf(int p) {
  if (p == GREEN) return GREEN_MS;
  if (p == YELLOW) return YELLOW_MS;
  return RED_MS;
}

static void enter(int p, unsigned long now_ms) {
  phase = p;
  phaseStart = now_ms;
  show(p);
  stateName = p == GREEN ? "GREEN" : (p == YELLOW ? "YELLOW" : "RED");
  sk_log(stateName, p);
}

}  // namespace lights

void app_setup() {
  lights::show(lights::OFF);
  lights::running = false;
  lights::stateName = "IDLE";
}

bool app_run(int mode, long a, long b, long c, unsigned long now_ms) {
  (void)b;
  (void)c;
  if (mode != SK_MODE_TEST || lights::running) return false;
  if (a < 1 || a > MAX_CYCLES) return false;
  lights::cyclesLeft = (int)a;
  lights::running = true;
  lights::enter(lights::GREEN, now_ms);
  return true;
}

void app_loop(unsigned long now_ms) {
  if (!lights::running) return;
  if (now_ms - lights::phaseStart < lights::durationOf(lights::phase)) return;

  if (lights::phase == lights::GREEN) {
    lights::enter(lights::YELLOW, now_ms);
  } else if (lights::phase == lights::YELLOW) {
    lights::enter(lights::RED, now_ms);
  } else {
    lights::cyclesLeft--;
    if (lights::cyclesLeft > 0) {
      lights::enter(lights::GREEN, now_ms);
    } else {
      lights::show(lights::OFF);
      lights::phase = lights::OFF;
      lights::running = false;
      lights::stateName = "DONE";
      sk_log("DONE", 0);
    }
  }
}

void app_stop(unsigned long now_ms) {
  (void)now_ms;
  lights::show(lights::OFF);
  if (lights::running) {
    lights::running = false;
    lights::stateName = "STOPPED";
    sk_log("STOPPED", 0);
  }
}

bool app_busy() { return lights::running; }

const char* app_state() { return lights::stateName; }

#endif
