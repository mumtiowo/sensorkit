---
inclusion: always
---
# Technology

- Python 3.10+ for SensorKit (`sensorkit/`): OpenCV ArUco detection, numpy, the
  `mcp` 2.x SDK (`MCPServer`, stdio transport). Standard library HTTP only
  (no web framework) for the virtual rig and dashboard.
- Firmware: ESP32 with the Arduino core, compiled and uploaded through Arduino
  CLI. The same `app_logic.h` is compiled with g++ for the virtual rig.
- Device protocol: `sensorkit/firmware/SensorKitDevice` (HTTP `/info /run /stop /status /log`).
- Tests: pytest + hypothesis (property-based tests for verdict and segmentation
  logic). `tests/test_e2e_virtual.py` runs the whole loop over MCP on the virtual rig.

Commands:
- `python -m sensorkit sim` - start the virtual rig (port 8765)
- `python -m sensorkit dashboard` - browser dashboard (http://127.0.0.1:8780)
- `python -m pytest` - all tests; `python scripts/virtual_e2e.py` - narrated rehearsal
- `python -m sensorkit compile <app> --target esp32` - real firmware build
