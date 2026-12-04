// Score Counter behaviour: count from 0 up to a number on a one-digit 7-segment display.
//
// Pure C++ (no Arduino calls) so the SensorKit virtual rig can run it unchanged.
//   SK_MODE_TEST: a = last number (1..9)
// Channels 0..6 drive the display's seven segment pins (1 = lit).
#ifndef APP_LOGIC_H
#define APP_LOGIC_H

#include "app_config.h"
#include "sk_hal.h"

namespace counter {

// Segments a..g for the digits 0..9 (bit 0 = a ... bit 6 = g).
static const uint8_t kDigits[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};

static bool running = false;
static bool holding = false;
static int value = 0;
static int last = 0;
static unsigned long since = 0;
static const char* stateName = "IDLE";

static void showBits(uint8_t bits) {
  for (int seg = 0; seg < 7; ++seg) {
    int pin = SEGMENT_PINS_REVERSED ? 6 - seg : seg;
    sk_output((uint8_t)pin, (bits >> seg) & 1);
  }
}

static void show(int n, unsigned long now_ms) {
  value = n;
  since = now_ms;
  showBits(kDigits[n]);
  sk_log("SHOW", n);
}

}  // namespace counter

void app_setup() {
  counter::showBits(0);
  counter::running = false;
  counter::stateName = "IDLE";
}

bool app_run(int mode, long a, long b, long c, unsigned long now_ms) {
  (void)b;
  (void)c;
  if (mode != SK_MODE_TEST || counter::running) return false;
  if (a < 1 || a > 9) return false;
  counter::running = true;
  counter::holding = false;
  counter::last = (int)a;
  counter::stateName = "COUNTING";
  counter::show(0, now_ms);
  return true;
}

void app_loop(unsigned long now_ms) {
  if (!counter::running) return;
  if (counter::holding) {
    if (now_ms - counter::since < HOLD_MS) return;
    counter::showBits(0);
    counter::running = false;
    counter::stateName = "DONE";
    sk_log("DONE", counter::value);
    return;
  }
  if (now_ms - counter::since < COUNT_MS) return;
  if (counter::value < counter::last) {
    counter::show(counter::value + 1, now_ms);
  } else {
    counter::holding = true;
    counter::since = now_ms;
  }
}

void app_stop(unsigned long now_ms) {
  (void)now_ms;
  counter::showBits(0);
  if (counter::running) {
    counter::running = false;
    counter::stateName = "STOPPED";
    sk_log("STOPPED", 0);
  }
}

bool app_busy() { return counter::running; }

const char* app_state() { return counter::stateName; }

#endif
