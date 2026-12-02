// Phantom Getaway tunable values.
//
// SensorKit's calibrate_component tool measures the real car with the camera
// and suggests new values. Kiro updates this file, recompiles, uploads and
// reruns the locked test.
#ifndef APP_CONFIG_H
#define APP_CONFIG_H

// Motor power, 0-255. Equal values do not guarantee equal wheel speeds.
#define LEFT_PWM 180
#define RIGHT_PWM 180

// Forward speed in cm per second at the motor powers above.
#define CM_PER_SECOND 50.0f

// Extra drive time that compensates for motor spin-up, in milliseconds.
#define START_COMP_MS 0

// Safety limit for any single drive, in milliseconds.
#define MAX_DRIVE_MS 6000

#endif
