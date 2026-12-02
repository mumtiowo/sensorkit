// SensorKit hardware abstraction.
//
// Application firmware is split into two parts:
//   app_logic.h  - behaviour (state machines, timing). Pure C++, no Arduino calls.
//   <app>.ino    - pin wiring. Implements sk_output() for the real board.
//
// The same app_logic.h runs on the ESP32 and inside the SensorKit virtual rig,
// so a test that passes virtually exercised the exact behaviour code that will
// be flashed to the board.
#ifndef SK_HAL_H
#define SK_HAL_H

#include <stdint.h>

#define SK_MODE_TEST 0       // run the behaviour under test (a = app-defined argument)
#define SK_MODE_CALIBRATE 1  // app-defined calibration action

// ---- Implemented by the application (app_logic.h) ----
void app_setup();
bool app_run(int mode, long a, long b, long c, unsigned long now_ms);
void app_stop(unsigned long now_ms);
void app_loop(unsigned long now_ms);
bool app_busy();
const char* app_state();

// ---- Implemented by the sketch (.ino) on hardware, or by the virtual rig ----
// channel: app-defined output channel. value: PWM (-255..255) or logic level (0/1).
void sk_output(uint8_t channel, int value);

// ---- Implemented by SensorKitDevice on hardware, or by the virtual rig ----
// Records what the firmware *believes* it is doing, timestamped from run start.
// SensorKit compares this log with what the camera actually observed.
void sk_log(const char* event, long value);

#endif
