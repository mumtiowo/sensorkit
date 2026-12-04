// RGB Status: SensorKit example for the color_timing measure.
// ESP32 + one common-cathode RGB LED, each colour leg through a 220 ohm resistor.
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

// ---- Wiring: the LED's pins in R, G, B order ----
const int LED_PINS[3] = {25, 26, 27};

void sk_output(uint8_t channel, int value) {
  if (channel > 2) return;
  ledcWrite(LED_PINS[channel], value < 0 ? 0 : (value > 255 ? 255 : value));
}

void setup() {
  Serial.begin(115200);
  for (int pin : LED_PINS) ledcAttach(pin, 5000, 8);
  app_setup();
  SensorKit::begin("rgb-status", "rgb-status", SK_FIRMWARE_HASH, SK_WIFI_SSID, SK_WIFI_PASSWORD);
}

void loop() { SensorKit::handle(); }
