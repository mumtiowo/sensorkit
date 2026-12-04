// Phantom Getaway tunable values.
//
// SensorKit's calibrate_component tool measures the real car with the camera
// and suggests new values. Kiro updates this file, recompiles, uploads and
// reruns the locked test.
#ifndef APP_CONFIG_H
#define APP_CONFIG_H

// Motor power, 0-255. Equal values do not guarantee equal wheel speeds.
// run 20261204-191837-687e: turned 56.8 deg at 180/169; calibration 20261204-192023-aee5: right wheel ~45% faster.
// RIGHT_PWM below 140 approved by developer.
// run 20261204-192239-1ae8: turned -13.1 deg at 180/81; interpolated with 687e (+56.8 at 180/169) -> 98.
#define LEFT_PWM 180
#define RIGHT_PWM 98

// Forward speed in cm per second at the motor powers above.
// calibration 20261204-192023-aee5 measured 24.14 cm/s.
#define CM_PER_SECOND 24.14f

// Extra drive time that compensates for motor spin-up, in milliseconds.
// calibration 20261204-192023-aee5: spin-up lag 69 ms.
#define START_COMP_MS 68

// Start kick: both motors at KICK_PWM for KICK_MS, then LEFT_PWM / RIGHT_PWM.
// runs 3b61/6764/d083: car drifted negative at start (right wheel slow to spin up at PWM 98), lateral -1.4..-8.9 cm.
#define KICK_PWM 180
#define KICK_MS 100

// Safety limit for any single drive, in milliseconds.
#define MAX_DRIVE_MS 6000

#endif
