---
name: add-hardware-app
description: Create a new SensorKit application (firmware + scene + contracts) on top of the unchanged skeleton
---

# Add a hardware app

SensorKit core must not change. A new app is a folder under `apps/<name>/`.

## Step 1: Choose a measurement type
- Something moves on a flat surface (car, conveyor item, gate arm tip): `planar_motion`
  with an ArUco marker (DICT_4X4_50) on the moving part.
- Lights or indicators change over time: `light_timing`.
If neither fits, stop and tell the developer a new measurement function is needed in
`sensorkit/core/measurement.py`; do not fake it.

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
