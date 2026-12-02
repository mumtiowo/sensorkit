# Requirements: Phantom Getaway (app 1)

A two-motor robot car must drive a requested distance in a straight line and stop inside the garage.

### R1 Straight drive
1. WHEN SensorKit sends `run mode=0 a=<cm>` THEN the car SHALL drive forward and stop after approximately `<cm>` centimetres.
2. The car SHALL stay within ±4 cm sideways and ±8° heading of its start line at the final position.
3. The 100 cm drive SHALL end within ±5 cm of 100 cm (contract `pg-drive-100`).
4. A 60 cm drive SHALL end within ±4 cm of 60 cm (contract `pg-drive-60`), proving the fix generalises.

### R2 Calibration
1. WHEN SensorKit sends `run mode=1 a=<left> b=<right> c=<ms>` THEN the car SHALL drive with those motor powers for `<ms>` milliseconds.
2. Motor powers and speed SHALL be tunable in `app_config.h` only.

### R3 Safety
1. Every drive SHALL stop within `MAX_DRIVE_MS`.
2. `stop` SHALL switch both motors off immediately.

### Measurement
`planar_motion` with object marker ID 4 on the car; reference markers 0–3 at (0,0), (130,0), (130,70), (0,70) cm.
