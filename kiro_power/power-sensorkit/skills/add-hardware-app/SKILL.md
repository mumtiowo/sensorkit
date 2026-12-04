---
name: add-hardware-app
description: Create a new SensorKit application (firmware + scene + contracts) on top of the unchanged skeleton
---

# Add a hardware app

SensorKit core must not change. A new app is a folder under `apps/<name>/`.

## Step 1: Choose a measurement type
Call `list_sensorkit_apps`; its `measurement_types` lists the catalogue. Pick one:
- Drives from A to B: `planar_motion`. Follows a line: `path_follow`. Balances: `tilt_balance`.
- Rotates around a pivot (servo, arm, gripper): `joint_angle`.
- Moves along an axis (printer, CNC, slider): `linear_position`. Moves when commanded
  (solenoid, lock, gate): `actuation`. Puts objects in bins: `zone_check`.
- Lights on/off: `light_timing`. Colours: `color_timing`. Liquid: `liquid_level`.
- 7-segment or LED matrix: `segment_display`. OLED/LCD text: `display_text` (needs Tesseract).
Marker measures need an ArUco marker (DICT_4X4_50) on the moving part. Settings and
metrics for each type are in `docs/MEASURES.md`; `examples/` has working demos.
If nothing fits, stop and tell the developer a new measure is needed in
`sensorkit/core/measures/`; do not fake it.

## Step 2: Firmware
Create `apps/<name>/firmware/<sketch>/` with:
- `app_config.h` - tunable `#define`s
- `app_logic.h` - implements `app_setup`, `app_run(mode,a,b,c,now)`, `app_stop`,
  `app_loop(now)`, `app_busy`, `app_state` from `sk_hal.h`. Pure C++, outputs via
  `sk_output(channel, value)`, beliefs via `sk_log("EVENT", value)`. Bound every run.
- `<sketch>.ino` - pins, `sk_output()` implementation, `SensorKit::begin(...)` and
  `SensorKit::handle()` (copy the pattern from `apps/haunted-crossing`).

## Step 3: Scene
Write `apps/<name>/sensorkit.app.json`: reference marker IDs and positions in cm,
marker size, and the measurement block. Copy units and keys from an existing app.

## Step 4: Contract templates
Add `apps/<name>/contracts/<template>.json` with metrics from the chosen type.

## Step 5: Verify
`compile_firmware(<name>, "virtual")` must succeed. Ask the developer to add a rig
entry for the device and camera in `sensorkit.rig.json` (you may not edit it).
