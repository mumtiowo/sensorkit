# Design: SensorKit core skeleton

## Data flow
```
Kiro ──MCP──> mcp_server ──> runner.run_physical_test(contract)
                               │ contract.verify (hash vs ledger)
                               │ device_link.info  (firmware hash check)
                               │ camera.Recorder   (timestamped frames, background thread)
                               │ device_link.run / wait_until_idle / log
                               ▼
                    measurement.measure ──> verdict.evaluate ──> evidence.save_run
```

## Key decisions
| Decision | Alternatives | Why |
|---|---|---|
| ArUco markers + homography from marker centres | Train a detector; colour tracking | OpenCV ships it, sub-cm accuracy, no training data |
| Verdict uses value ± uncertainty, three outcomes | Simple threshold | A noisy camera must never turn a near-miss into PASS |
| Ledger hash + read-only file + PreToolUse hook | Steering only | Steering is advice; the hook enforces and the hash detects anything that slips through |
| Firmware split: `app_logic.h` (pure C++) + `.ino` (pins) | Full ESP32 emulation (QEMU/Wokwi) | Same behaviour code runs on the board and in a 1 ms host simulation; fast and free |
| HTTP device protocol on the ESP32 | Serial only | Car moves untethered; serial kept as debug fallback |
| Snapshot camera (`/shot.jpg`) or OpenCV stream | Stream only | Phone apps like IP Webcam serve snapshots; the virtual rig uses the same path |
| Browser dashboard beside Kiro | Custom Kiro panel | Lower risk before the deadline (feasibility guide §10) |
| Real-time virtual rig | Simulated clock | Exercises the exact timing path real hardware uses |

## Measurement types
- `planar_motion`: object marker pose per frame; start = median of pre-roll, end = median after `settle_s`. Metrics in the start-heading frame.
- `light_timing`: mean V (HSV) inside each light's circle mapped through the homography; per-light adaptive threshold; run-length segments with glitch merging (`min_segment_s`).

## Uncertainty
- position: `position_uncertainty_cm` + half the reference-marker size error + 2σ of rest samples; differences × √2.
- timing: `timing_uncertainty_s` + median frame interval.

## Correctness properties (property-based tests)
- P1 PASS implies the whole interval is inside the range; FAIL implies wholly outside.
- P2 More uncertainty never flips PASS↔FAIL; it can only move towards INCONCLUSIVE.
- P3 Overall verdict: any FAIL → FAIL, else any INCONCLUSIVE → INCONCLUSIVE, else PASS.
- P4 Light segments are contiguous, cover the recording, and neighbours differ.
