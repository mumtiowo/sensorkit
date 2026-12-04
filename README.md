# 🎃 SensorKit

**Kiro writes the firmware. The camera decides whether it works.**

Firmware can compile, run and print `ARRIVED` while the robot is stuck against a
wall. SensorKit gives Kiro a way to see what the hardware physically did: a phone
camera watches the bench, SensorKit measures the result in centimetres and
seconds, and Python returns **PASS**, **FAIL** or **INCONCLUSIVE** against
requirements the developer locked before any code was written. Kiro reads the
evidence, fixes the firmware, and the same locked test runs again.

Kiroween 2026 · Skeleton Crew. One reusable skeleton, two applications:

| | Phantom Getaway | Haunted Crossing |
|---|---|---|
| Hardware | ESP32 + two DC motors | ESP32 + three LEDs |
| Measures | position, drift, heading | light timing and order |
| Typical bug found | car curves right, stops short | LED module is active-low |
| Fix Kiro makes | motor PWM trim from calibration | `LED_ACTIVE_LOW 1` |

Both apps use `sensorkit/` unchanged. Each app is only firmware, a scene file
and contract templates.

## Real-hardware results

On 4 December 2026 we ran Phantom Getaway on a scrap build: an ESP32 and two DC
motors on a cardboard chassis, with a bent left wheel and a USB tether, filmed
by a phone camera overhead. The locked contract `pg-drive-60` v1 asks for
60 ± 4 cm forward, 0 ± 4 cm sideways and 0 ± 8° heading.

| Run | Firmware | Distance | Sideways | Heading | Verdict |
|---|---|---|---|---|---|
| First-draft firmware, `20261204-191229-test-pg-drive-60-3df9` | `3f7c5c499727` | 24.5 ± 2.1 cm | +5.4 ± 2.1 cm | +25.5 ± 3.8° | FAIL |
| Best run, `20261204-192503-test-pg-drive-60-3b61` | `9807a1e5313c` | 61.3 ± 2.0 cm | −1.4 ± 2.0 cm | +5.4 ± 3.8° | INCONCLUSIVE |
| `20261204-192740-test-pg-drive-60-d083` | `9807a1e5313c` | 61.5 ± 2.3 cm | −8.9 ± 2.3 cm | −0.2 ± 5.3° | FAIL |
| `20261204-193016-test-pg-drive-60-5352` | `66230ce46a3f` | 58.5 ± 2.1 cm | −7.7 ± 2.1 cm | +1.0 ± 3.7° | FAIL |

Sideways: positive means left of the line, negative means right.

We tested on real scrap hardware. The loop took the car from 24.5 cm forward
and 25.5° off course to 61.3 cm forward and 1.4 cm off the line. No run has
reached PASS yet. The first-draft firmware logged `ARRIVED` while the car had
stopped 24.5 cm from the start. The best run is INCONCLUSIVE because its heading
interval (5.4 ± 3.8°) crosses the 8° limit. Run
`20261204-192648-test-pg-drive-60-6764` was also INCONCLUSIVE (61.4 cm, −3.2 cm,
3.4°), this time on sideways drift. The two runs after it FAILED on sideways
drift, so the result does not repeat reliably yet.

In total there were 12 test runs and 4 calibration runs. The verdicts were
0 PASS, 3 INCONCLUSIVE and 9 FAIL; in 2 of the FAILs the car did not move. The
whole loop ran inside a Kiro chat with the `hardware-fixer` agent: measure,
diagnose a motor imbalance, change the calibration, compile, upload, rerun.

## Ready-to-use measures

Pick a measure for your hardware in `sensorkit.app.json`; no SensorKit code to write.

| Measure | For |
|---|---|
| `planar_motion` | robot cars, carts |
| `light_timing` | traffic lights, status LEDs |
| `joint_angle` | servos, robot arms, pan-tilt, grippers |
| `path_follow` | line followers, maze robots |
| `tilt_balance` | self-balancing and walking robots |
| `linear_position` | 3D printers, CNC, camera sliders, plotters |
| `actuation` | solenoids, locks, gates, valves |
| `zone_check` | sorters, conveyors, pick-and-place |
| `color_timing` | RGB LEDs, WS2812 strips |
| `liquid_level` | pumps, plant watering, dispensers |
| `segment_display` | 7-segment displays, LED matrices |
| `display_text` | OLED / LCD screens (OCR with Tesseract) |

`planar_motion` (Phantom Getaway) is the only measure with real-hardware runs so
far. `light_timing` (Haunted Crossing) has run only on the virtual rig. The
other ten are tested on synthetic camera data, and three have virtual-rig demos in
`examples/` (`servo-sweep`, `rgb-status`, `score-counter`). Settings and
metrics for each: [docs/MEASURES.md](docs/MEASURES.md).

## How it works

```
Developer: "drive 100 cm into the garage"
  -> Kiro drafts a contract (100 ± 5 cm, drift ± 4 cm, heading ± 8°)
  -> developer approves -> contract locked (SHA-256 in an append-only ledger)
  -> Kiro writes firmware -> compile_firmware -> upload_firmware
  -> run_physical_test: camera records, device runs, SensorKit measures and judges
  -> FAIL: "firmware said ARRIVED at 2.0 s; camera saw 65 cm, 20 cm right, -34°"
  -> Kiro calibrates, edits app_config.h, uploads, reruns the SAME contract -> PASS
```

## Try it in your browser

**[Step through a recorded session](https://mumtiowo.github.io/sensorkit/tryout/)**:
approve the test, watch the car miss the garage, see the camera's numbers next
to what the firmware believed, follow the calibration and the fix, and watch the
same locked test pass. The traffic light is there too. Everything on the page
is SensorKit's recorded output from the virtual rig (`docs/tryout/`, re-record
with `python scripts/record_tryout.py`).

## Quick start (virtual hardware, no boards needed)

Requirements: Python 3.10+, a C++ compiler (`g++`; on Windows MSYS2/MinGW).

```bash
pip install -e ".[dev]"
python -m sensorkit sim          # terminal 1: virtual ESP32s + virtual phone camera
python -m sensorkit dashboard    # terminal 2: http://127.0.0.1:8780
python scripts/virtual_e2e.py    # narrated FAIL -> FIX -> PASS for both apps (~80 s)
python -m pytest                 # all tests, including the end-to-end MCP test
```

The virtual rig runs each app's real `app_logic.h` compiled for the PC,
simulates the physics (the virtual car's right motor is 11% weaker; the virtual
LED module is active-low), and renders camera frames with real ArUco markers
that go through the same detection code as a phone camera.

## Use it from Kiro

1. Copy `config/kiro-mcp.example.json` to `.kiro/settings/mcp.json` (or install the
   power: Kiro → Powers → Add Custom Power → Import from folder → `kiro_power/power-sensorkit`).
2. Start the virtual rig, open the dashboard.
3. Ask Kiro: *"Use SensorKit to make Phantom Getaway drive 100 cm into the garage."*
   Or pick the `hardware-fixer` custom agent.

## Real hardware

See [docs/HARDWARE_TEST_PLAN.md](docs/HARDWARE_TEST_PLAN.md) for wiring, marker
printing, camera setup and the test-day checklist.

```bash
arduino-cli core install esp32:esp32
python -m sensorkit compile phantom-getaway --target esp32
python -m sensorkit upload phantom-getaway --target esp32 --port COM5
```

## What is in the skeleton

| Module | Role |
|---|---|
| `core/contract.py` | draft → locked contracts, ledger, tamper detection, versions |
| `core/camera.py` | phone/webcam sources, ArUco detection, pixel → cm homography |
| `core/measurement.py` | measure registry, `planar_motion` and `light_timing`, each value with an uncertainty |
| `core/measures/` | the ready-to-use catalogue (marker, region and OCR measures) |
| `core/verdict.py` | PASS only if the whole uncertainty interval is in range |
| `core/firmware.py` | Arduino CLI / g++ builds, firmware hash, stale-build checks |
| `core/runner.py` | capture, run, measure, judge, store |
| `core/calibration.py` | measured motor model → suggested PWM, speed, spin-up lag |
| `core/evidence.py` | write-once run folders with overlay and timeline images |
| `firmware/SensorKitDevice` | Arduino library: `/info /run /stop /status /log` on the ESP32 |
| `mcp_server/` | 15 MCP tools for Kiro |
| `sim/` | virtual rig |
| `dashboard/` | live camera, approvals, results, STOP |

How Kiro was used to build this: [docs/KIRO_USAGE.md](docs/KIRO_USAGE.md).
Team handoff and submission checklist: [docs/HANDOFF.md](docs/HANDOFF.md).

## Working on SensorKit itself

The `sensorkit-guard-protected` hook blocks agent edits to `sensorkit/core`,
`sensorkit/sim`, `sensorkit/mcp_server`, `sensorkit/firmware`, the rig profile,
`.sensorkit/` and the hooks. To change the skeleton on purpose, launch Kiro with
`SENSORKIT_UNLOCK_CORE=1` in its environment, or disable the hook in the Kiro
panel, and turn it back on afterwards.

## Safety

Real runs move hardware. Uploads and runs ask for approval, every run has a
firmware time limit, any error sends `/stop`, and the dashboard has a STOP
button. Keep a physical power switch on the car.

## License

MIT
