// Score Counter: SensorKit example for the segment_display measure.
// ESP32 + one common-cathode 7-segment digit, each segment through a 220 ohm resistor.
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

// ---- Wiring: the ESP32 pins connected to display pins 1..7 ----
const int SEGMENT_PINS[7] = {13, 12, 14, 27, 26, 25, 33};

void sk_output(uint8_t channel, int value) {
  if (channel > 6) return;
  digitalWrite(SEGMENT_PINS[channel], value ? HIGH : LOW);
}

void setup() {
  Serial.begin(115200);
  for (int pin : SEGMENT_PINS) pinMode(pin, OUTPUT);
  app_setup();
  SensorKit::begin("score-counter", "score-counter", SK_FIRMWARE_HASH, SK_WIFI_SSID, SK_WIFI_PASSWORD);
}

void loop() { SensorKit::handle(); }
