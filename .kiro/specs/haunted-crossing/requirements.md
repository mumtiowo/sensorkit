# Requirements: Haunted Crossing (app 2)

A traffic light must run green → yellow → red with exact timings.

### R1 Timing
1. WHEN SensorKit sends `run mode=0 a=<cycles>` THEN the light SHALL run `<cycles>` green-yellow-red cycles and then switch off.
2. Green SHALL stay on 5.0 ± 0.3 s, yellow 2.0 ± 0.3 s and red 5.0 ± 0.3 s.
3. At most one light SHALL be on at a time (overlap ≤ 0.2 s).
4. The observed order SHALL be green, yellow, red.

### R2 Hardware variants
1. The firmware SHALL support LED modules that light on HIGH or on LOW (`LED_ACTIVE_LOW`).

### Measurement
`light_timing` with reference markers 0–3 at (0,0), (40,0), (40,50), (0,50) cm around the board; light centres red (20,37), yellow (20,25), green (20,13) cm.
