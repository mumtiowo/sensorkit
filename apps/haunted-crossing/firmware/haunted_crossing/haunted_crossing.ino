// Haunted Crossing: SensorKit demo app 2.
// ESP32 + three LEDs (or a traffic light LED module).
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

// ---- Wiring: change these to match your board ----
const int RED_PIN = 25;
const int YELLOW_PIN = 26;
const int GREEN_PIN = 27;

void sk_output(uint8_t channel, int value) {
  int pin = channel == CH_RED ? RED_PIN : (channel == CH_YELLOW ? YELLOW_PIN : GREEN_PIN);
  digitalWrite(pin, value ? HIGH : LOW);
}

void setup() {
  Serial.begin(115200);
  pinMode(RED_PIN, OUTPUT);
  pinMode(YELLOW_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  app_setup();
  SensorKit::begin("haunted-crossing", "haunted-crossing", SK_FIRMWARE_HASH, SK_WIFI_SSID,
                   SK_WIFI_PASSWORD);
}

void loop() { SensorKit::handle(); }
