---
inclusion: fileMatch
fileMatchPattern: ["apps/**/firmware/**"]
---
# Editing SensorKit app firmware

- Change behaviour in `app_logic.h` and numbers in `app_config.h`. Only touch the
  `.ino` for pin wiring.
- Keep `app_logic.h` free of `Arduino.h`, `delay()`, `millis()` and `Serial`.
  Time arrives as `now_ms`; never block. The virtual rig runs this file on a PC.
- Every run must end: keep a hard limit such as `MAX_DRIVE_MS` and make
  `app_stop()` put outputs in a safe state.
- When you fix a measured failure, add a one-line comment saying which
  SensorKit run motivated the change, e.g. `// run 20261202-1949: car drifted right`.
- After editing: `compile_firmware` -> `upload_firmware` -> `run_physical_test`
  on the same locked contract. Report the new run id and measurements.
