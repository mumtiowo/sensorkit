// Servo Sweep tunable values.
#ifndef APP_CONFIG_H
#define APP_CONFIG_H
// Pulse widths, in microseconds, that the servo maps to 0 and 180 degrees.
// Many examples use 1000-2000 us; many hobby servos (SG90, MG996R) need a wider range.
#define SERVO_MIN_US 1000
#define SERVO_MAX_US 2000
// Time the arm gets to reach each angle, in milliseconds.
#define STEP_MS 1000
// Angle the arm rests at after boot and after a run, in degrees.
#define REST_DEG 90
// Maximum number of sweeps per run.
#define MAX_SWEEPS 3
#endif
