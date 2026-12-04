# Accuracy benchmark

`python scripts/benchmark_accuracy.py` renders camera frames with a known ground
truth on SensorKit's virtual camera (real ArUco markers, sensor noise, JPEG
compression), runs SensorKit's real measurement and verdict code, and compares.
These are **synthetic frames, not real hardware**: they test SensorKit's
measurement and verdict logic, not a real phone camera. Seed 2026, so every
number below is reproducible. Generated in 578 s.

## Phantom Getaway: 60 random drives, contract `pg-drive-100`

Each drive ends at a random distance (80 to 120 cm), sideways drift (-9 to 9 cm)
and heading (-18° to 18°), so some drives meet the contract and some do not.

| Metric | Mean error | 95th percentile | Worst |
|---|---|---|---|
| `distance_cm` | 0.03 cm | 0.07 cm | 0.07 cm |
| `lateral_cm` | 0.03 cm | 0.06 cm | 0.09 cm |
| `heading_error_deg` | 0.24 ° | 0.58 ° | 0.63 ° |

| Verdict compared with the truth | Runs |
|---|---|
| Correct PASS or FAIL | 51 of 60 |
| INCONCLUSIVE (too close to a limit to call) | 9 of 60 |
| **Wrong PASS** (hardware out of spec, SensorKit said PASS) | **0 of 60** |
| Wrong FAIL (hardware in spec, SensorKit said FAIL) | 0 of 60 |

## Haunted Crossing: 30 random light cycles, contract `hc-one-cycle`

Each cycle has random durations: green and red 4.4 to 5.6 s, yellow 1.5 to 2.5 s.

| Metric | Mean error | 95th percentile | Worst |
|---|---|---|---|
| `green_s` | 0.01 s | 0.02 s | 0.02 s |
| `yellow_s` | 0.02 s | 0.04 s | 0.04 s |
| `red_s` | 0.01 s | 0.02 s | 0.04 s |

| Verdict compared with the truth | Runs |
|---|---|
| Correct PASS or FAIL | 20 of 30 |
| INCONCLUSIVE (too close to a limit to call) | 10 of 30 |
| **Wrong PASS** (hardware out of spec, SensorKit said PASS) | **0 of 30** |
| Wrong FAIL (hardware in spec, SensorKit said FAIL) | 0 of 30 |

## Why there are INCONCLUSIVE results

SensorKit returns PASS only when the whole `value ± uncertainty` interval is
inside the limit, and FAIL only when it is wholly outside. A value within its
uncertainty of a limit is INCONCLUSIVE by design: the camera cannot honestly
decide it, so SensorKit does not guess.
