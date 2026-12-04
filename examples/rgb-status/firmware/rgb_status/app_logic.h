// RGB Status behaviour: a self-test that shows red, green and blue on one RGB LED.
//
// Pure C++ (no Arduino calls) so the SensorKit virtual rig can run it unchanged.
//   SK_MODE_TEST: a = number of red-green-blue cycles (1..MAX_CYCLES)
// Channels 0, 1, 2 carry the PWM level (0-255) of the LED's first, second and third pin.
#ifndef APP_LOGIC_H
#define APP_LOGIC_H

#include "app_config.h"
#include "sk_hal.h"

#define CH_PIN1 0
#define CH_PIN2 1
#define CH_PIN3 2

namespace rgb {

enum Color { OFF = -1, RED = 0, GREEN = 1, BLUE = 2 };

static bool running = false;
static int color = OFF;
static int cyclesLeft = 0;
static unsigned long colorStart = 0;
static const char* stateName = "IDLE";

static void write(int r, int g, int b) {
  if (SWAP_RED_GREEN) {
    int t = r;
    r = g;
    g = t;
  }
  sk_output(CH_PIN1, r);
  sk_output(CH_PIN2, g);
  sk_output(CH_PIN3, b);
}

static void show(int c, unsigned long now_ms) {
  color = c;
  colorStart = now_ms;
  write(c == RED ? BRIGHTNESS : 0, c == GREEN ? BRIGHTNESS : 0, c == BLUE ? BRIGHTNESS : 0);
  stateName = c == RED ? "RED" : (c == GREEN ? "GREEN" : "BLUE");
  sk_log(stateName, c);
}

}  // namespace rgb

void app_setup() {
  rgb::write(0, 0, 0);
  rgb::running = false;
  rgb::stateName = "IDLE";
}

bool app_run(int mode, long a, long b, long c, unsigned long now_ms) {
  (void)b;
  (void)c;
  if (mode != SK_MODE_TEST || rgb::running) return false;
  if (a < 1 || a > MAX_CYCLES) return false;
  rgb::running = true;
  rgb::cyclesLeft = (int)a;
  rgb::show(rgb::RED, now_ms);
  return true;
}

void app_loop(unsigned long now_ms) {
  if (!rgb::running) return;
  if (now_ms - rgb::colorStart < COLOR_MS) return;
  if (rgb::color == rgb::RED) {
    rgb::show(rgb::GREEN, now_ms);
  } else if (rgb::color == rgb::GREEN) {
    rgb::show(rgb::BLUE, now_ms);
  } else if (--rgb::cyclesLeft > 0) {
    rgb::show(rgb::RED, now_ms);
  } else {
    rgb::write(0, 0, 0);
    rgb::color = rgb::OFF;
    rgb::running = false;
    rgb::stateName = "DONE";
    sk_log("DONE", 0);
  }
}

void app_stop(unsigned long now_ms) {
  (void)now_ms;
  rgb::write(0, 0, 0);
  if (rgb::running) {
    rgb::running = false;
    rgb::stateName = "STOPPED";
    sk_log("STOPPED", 0);
  }
}

bool app_busy() { return rgb::running; }

const char* app_state() { return rgb::stateName; }

#endif
