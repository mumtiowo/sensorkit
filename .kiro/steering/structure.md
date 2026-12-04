---
inclusion: always
---
# Project structure

```
sensorkit/                 reusable skeleton (apps never modify it)
  core/                    camera, contract, measurement, verdict, device_link, evidence, firmware, calibration, runner
  mcp_server/              MCP tools Kiro calls
  sim/                     virtual rig: host harness, physics, rendered camera
  firmware/SensorKitDevice Arduino library: device side of the test protocol
  dashboard/               browser dashboard beside Kiro
apps/<app>/                one folder per application
  sensorkit.app.json       scene markers, measurement type, calibration settings
  contracts/*.json         contract templates (drafts until the developer approves)
  firmware/<sketch>/       <sketch>.ino (pins), app_logic.h (behaviour), app_config.h (tunables)
kiro_power/power-sensorkit installable Kiro Power
.sensorkit/                local state: locked contracts, ledger, evidence, builds (gitignored, protected)
```

Firmware conventions for every app:
- `app_logic.h` holds behaviour and must stay pure C++ (no Arduino calls) so the
  virtual rig can run it unchanged. Hardware access goes through `sk_output()`.
- Log what the firmware believes it is doing with `sk_log("EVENT", value)`;
  SensorKit compares this with the camera.
- Tunable numbers live in `app_config.h` as `#define`s.
- A new app needs: a sketch implementing the `sk_hal.h` interface, a
  `sensorkit.app.json` choosing an existing measurement type, and contract templates.
- `examples/<name>/` holds small demos of the measurement catalogue
  (`sensorkit/core/measures/`, documented in `docs/MEASURES.md`). They work like
  apps but are not the two Skeleton Crew applications.
