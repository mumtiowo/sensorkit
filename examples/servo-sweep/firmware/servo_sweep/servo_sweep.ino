// Servo Sweep: SensorKit example for the joint_angle measure.
// ESP32 + one hobby servo (signal on GPIO 18, servo powered from 5 V, common GND).
//
// Behaviour lives in app_logic.h and tunable values in app_config.h.
// This file only maps SensorKit output channels to pins.
#include <SensorKitDevice.h>

#if __has_include("sk_generated.h")
#include "sk_generated.h"  // written by SensorKit compile_firmware (firmware hash, Wi-Fi)
#else
#define SK_FIRMWARE_HASH "manual-build"
#define SK_WIFI_SSID ""
#define SK_WIFI_PASSWORD ""
#endif

#include "app_logic.h"

// ---- Wiring: change this to match your board ----
const int SERVO_PIN = 18;
const uint32_t SERVO_HZ = 50;   // one pulse every 20 ms
const uint8_t SERVO_BITS = 16;  // duty resolution

void sk_output(uint8_t channel, int value) {
  if (channel != CH_SERVO) return;
  // value is the pulse width in microseconds; 0 switches the pulse off.
  uint32_t duty = value > 0 ? (uint32_t)value * ((1UL << SERVO_BITS) - 1) / 20000UL : 0;
  ledcWrite(SERVO_PIN, duty);
}

void setup() {
  Serial.begin(115200);
  ledcAttach(SERVO_PIN, SERVO_HZ, SERVO_BITS);
  app_setup();
  SensorKit::begin("servo-sweep", "servo-sweep", SK_FIRMWARE_HASH, SK_WIFI_SSID, SK_WIFI_PASSWORD);
}

void loop() { SensorKit::handle(); }
