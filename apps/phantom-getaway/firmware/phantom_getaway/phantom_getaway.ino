// Phantom Getaway: SensorKit demo app 1.
// ESP32 + dual H-bridge (L298N or TB6612FNG) + two DC motors.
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

// ---- Wiring: change these to match your motor driver ----
// L298N: ENA/ENB -> *_EN (PWM), IN1..IN4 -> *_IN1/*_IN2.
// TB6612FNG: PWMA/PWMB -> *_EN, AIN1/AIN2/BIN1/BIN2 -> *_IN1/*_IN2, tie STBY to 3.3V.
const int LEFT_EN = 25;
const int LEFT_IN1 = 26;
const int LEFT_IN2 = 27;
const int RIGHT_EN = 33;
const int RIGHT_IN1 = 32;
const int RIGHT_IN2 = 14;

// Set to true if a wheel spins backwards when commanded forward.
const bool LEFT_REVERSED = false;
const bool RIGHT_REVERSED = false;

static void driveMotor(int en, int in1, int in2, bool reversed, int value) {
  if (reversed) value = -value;
  if (value > 0) {
    digitalWrite(in1, HIGH);
    digitalWrite(in2, LOW);
  } else if (value < 0) {
    digitalWrite(in1, LOW);
    digitalWrite(in2, HIGH);
  } else {
    digitalWrite(in1, LOW);
    digitalWrite(in2, LOW);
  }
  analogWrite(en, value < 0 ? -value : value);
}

void sk_output(uint8_t channel, int value) {
  if (channel == CH_LEFT_MOTOR) driveMotor(LEFT_EN, LEFT_IN1, LEFT_IN2, LEFT_REVERSED, value);
  if (channel == CH_RIGHT_MOTOR) driveMotor(RIGHT_EN, RIGHT_IN1, RIGHT_IN2, RIGHT_REVERSED, value);
}

void setup() {
  Serial.begin(115200);
  const int pins[] = {LEFT_EN, LEFT_IN1, LEFT_IN2, RIGHT_EN, RIGHT_IN1, RIGHT_IN2};
  for (int pin : pins) pinMode(pin, OUTPUT);
  app_setup();
  SensorKit::begin("phantom-getaway", "phantom-getaway", SK_FIRMWARE_HASH, SK_WIFI_SSID,
                   SK_WIFI_PASSWORD);
}

void loop() { SensorKit::handle(); }
