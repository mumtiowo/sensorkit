# SensorKit measures: the ready-to-use catalogue

A **measure** turns camera frames into numbers a contract can lock. Pick one in
your app's `sensorkit.app.json` with `"measurement": {"type": "<measure>", ...}`.
The verdict code never changes: every measure reports `value ± uncertainty`,
and SensorKit returns PASS only when the whole interval is inside the limit.

**Status:** `planar_motion` is the only measure with real-hardware runs so far
(Phantom Getaway, 4 December 2026; no PASS yet, see the README). `light_timing`
(Haunted Crossing) has run only on the virtual rig. The other ten measures are **tested on
synthetic camera data** (rendered frames with real ArUco markers, sensor noise
and JPEG compression, `tests/test_measures.py`) and three of them on the
virtual rig (`examples/`, `tests/test_examples_virtual.py`). They are not yet
proven on real hardware.

| Measure | Hardware | What it measures | Demo |
|---|---|---|---|
| `planar_motion` | robot cars, carts | distance, sideways drift, heading | `apps/phantom-getaway` |
| `light_timing` | traffic lights, status LEDs | time each light is on, overlap, order | `apps/haunted-crossing` |
| `joint_angle` | servos, robot arms, pan-tilt, grippers | angle at each commanded step, sweep, overshoot, settle time | `examples/servo-sweep` |
| `path_follow` | line followers, maze robots | max / mean distance from a reference path, % done, lap time | |
| `tilt_balance` | self-balancing and walking robots | max tilt, fell or not, time upright, drift | |
| `linear_position` | 3D printers, CNC, sliders, plotters | error at each commanded position, repeatability, drift (missed steps) | |
| `actuation` | solenoids, locks, gates, valves | moved or not, delay after the command, travel, hold, return | |
| `zone_check` | sorters, conveyors, pick-and-place | which zone each object ends in, time to sort | |
| `color_timing` | RGB LEDs, WS2812 strips | colour per region over time, colour order, final colour per pixel | `examples/rgb-status` |
| `liquid_level` | pumps, watering, dispensers | start / final / max level, fill time, overflow | |
| `segment_display` | 7-segment displays, LED matrices | values shown in order, final value, time per value | `examples/score-counter` |
| `display_text` | OLED / LCD screens | text read with OCR, texts in order, final text | |

## Common rules

- **Scene.** Four reference markers (`DICT_4X4_50`) at known positions in cm map
  pixels to centimetres. +x points right, **+y points to the top of the device**.
  For side views (`tilt_balance`, `liquid_level`) put the markers on a wall
  behind the hardware.
- **Firmware intent.** Log what the firmware believes with `sk_log("EVENT", value)`.
  Each measure compares those events with what the camera saw (`intent_vs_observed`).
- **Timing.** `pre_roll_s` and `post_roll_s` record the hardware at rest before
  and after the run; `settle_s` waits for it to stop moving. Rest frames are
  required for most measures.
- **INCONCLUSIVE, not FAIL,** when the evidence is unreliable: a reference
  marker is missing, the camera moved, the frame rate is too low, a value is
  too close to a limit, or (for OCR) Tesseract is not installed.
- **Metric semantics.** A metric that is `null` on valid evidence means the
  behaviour was never observed, and any requirement on it FAILs.

## Marker-based measures

### `joint_angle`
Marker on the arm tip; pivot at `pivot: [x, y]` or on `pivot_marker_id`.
Firmware logs `sk_log("TARGET", degrees)` for each commanded angle.

| Setting | Default | Meaning |
|---|---|---|
| `marker_id`, `pivot` or `pivot_marker_id` | required | arm marker and pivot |
| `zero_deg`, `direction` | `0`, `"ccw"` | which plane direction is 0°, and the positive direction |
| `target_event` | `"TARGET"` | log event that carries the commanded angle |
| `settle_band_deg` | `2` | band for `settle_time_s` |
| `angle_uncertainty_deg`, `position_uncertainty_cm` | `1.0`, `1.0` | camera uncertainty |

Metrics: `start_angle_deg`, `final_angle_deg`, `sweep_deg`, `min_angle_deg`,
`max_angle_deg`, `overshoot_deg`, `settle_time_s`, `max_step_error_deg`,
`mean_step_error_deg`, `repeatability_deg`, `steps_seen`.

### `path_follow`
Marker on the robot; `path: [[x, y], ...]` is the line it should follow.

Settings: `marker_id`, `path`, `finish_radius_cm` (5), `off_path_cm` (3).
Metrics: `max_deviation_cm`, `mean_deviation_cm`, `completion_pct`,
`reached_end`, `lap_time_s`, `off_path_s`, `final_distance_to_end_cm`.

### `tilt_balance`
Side camera. Marker on the robot body with its top edge pointing up when upright.

Settings: `marker_id`, `upright_deg` (90 = +y), `fall_deg` (45), `tilt_uncertainty_deg` (2).
Metrics: `max_tilt_deg`, `mean_abs_tilt_deg`, `tilt_rms_deg`, `final_tilt_deg`,
`fell`, `upright_s`, `drift_cm`.

### `linear_position`
Marker on the carriage. Firmware logs `sk_log("TARGET", position)` in
`target_unit_cm` units (default 0.1 cm, i.e. millimetres). Positions are measured
from the rest pose before the run, or from `origin: [x, y]`.

Settings: `marker_id`, `axis_deg` (0), `target_event`, `target_unit_cm`, `origin`.
Metrics: `final_position_cm`, `max_position_cm`, `max_position_error_cm`,
`mean_position_error_cm`, `repeatability_cm`, `drift_cm`, `off_axis_cm`, `steps_seen`.

### `actuation`
Marker on the moving part (bolt, plunger, gate arm). Firmware logs `ON` and `OFF`.

Settings: `marker_id`, `on_event` ("ON"), `off_event` ("OFF"), `threshold_cm`
(the larger of 0.5 and twice the position uncertainty).
Metrics: `actuated`, `travel_cm`, `latency_s`, `hold_s`, `release_latency_s`,
`returned`, `final_offset_cm`.

### `zone_check`
One marker per object. `zones: {"name": [x0, y0, x1, y1]}`, `objects: {"<marker id>": "zone"}`.
An object seen before but not after the run counts as missing (it left the work area).

Metrics: `correct_count`, `wrong_count`, `missing_count`, `all_correct`, `sort_time_s`.

## Region-based measures

### `color_timing`
`regions: {"name": {"center": [x, y], "radius_cm": r}}`. Each region is named
`off`, `white`, a palette colour (red, orange, yellow, green, cyan, blue,
purple, magenta, or your own `palette: {"name": hue_deg}`) or `unknown`.
Firmware logs the colour name (`sk_log("RED", 0)`).

Settings: `expected_sequence`, `sequence_region` (first region),
`repeat_sequence_by_run_arg`, `expected_final: {"region": "colour"}`,
`min_brightness` (120), `min_saturation` (70), `max_hue_error_deg` (25).
Metrics: `<colour>_s` for each expected colour, `sequence_ok`, `off_s`,
`wrong_color_s`, `cycle_s`, and with `expected_final`: `pixels_ok`, `wrong_pixels`.

### `liquid_level`
`column: [x0, y0, x1, y1]` is the inside of the container (side view).
Liquid is found by colour (`liquid_hsv: {"h": [lo, hi], "s_min": 60, "v_min": 40}`,
hue in degrees; use dyed water) or, without `liquid_hsv`, by change from the
first frame (only for containers that start empty).

Settings: `column`, `liquid_hsv`, `px_per_cm` (10), `overflow_cm` (0.5 cm below the top).
Metrics: `start_level_cm`, `final_level_cm`, `max_level_cm`, `rise_cm`,
`fill_time_s` (time to 95 % of the rise), `fill_rate_cm_s`, `overflow`.

### `segment_display`
7-segment: `digits: [{"center": [x, y], "width_cm": w, "height_cm": h, "slant_deg": 0}]`,
firmware logs `sk_log("SHOW", value)`.
LED matrix: `"layout": "grid"`, `box`, `rows`, `cols`,
`patterns: {"smile": ["0110", "1001"]}` (rows top to bottom), firmware logs the
pattern name as the event.

Settings: `expected_sequence`, `expected_final`, `min_contrast` (40), `lit_threshold` (150).
Metrics: `unreadable_s`, `values_seen`, `mean_step_s`, `min_step_s`,
`max_step_s`, `blank_s`, `final_number` (7-segment), and when configured
`sequence_ok`, `final_ok`.

### `display_text`
`region: [x0, y0, x1, y1]` is the screen. Needs Tesseract OCR:
`winget install UB-Mannheim.TesseractOCR` (Windows), `brew install tesseract`
(macOS) or `apt install tesseract-ocr` (Linux), then `pip install -e ".[ocr]"`.
Set `SENSORKIT_TESSERACT` if `tesseract` is not on PATH.

Settings: `px_per_cm` (40), `psm` (7 = one line, 6 = a block), `whitelist`,
`case_sensitive` (false), `invert` ("auto" handles light text on dark OLEDs),
`ocr_fps` (4), `expected_sequence`, `expected_final`.
Metrics: `texts_seen`, `blank_s`, and when configured `final_text_ok`,
`final_match_pct`, `sequence_ok`.

## Adding a measure

A measure is one function plus a `MeasureType` registration in
`sensorkit/core/measures/`. Use the helpers in `sensorkit/core/measure_base.py`
(`start_plane`, `track_marker`, `rectify`, `segment_states`, `state_intents`)
and add a test with rendered frames to `tests/test_measures.py`. The measures
live in `sensorkit/core`, so the guard hook protects them like the verdict code.
