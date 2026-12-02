# Requirements: SensorKit core skeleton

## Introduction
SensorKit lets Kiro verify firmware against what physically happened, measured
by a camera. The core must be reusable by any application without modification.

## Requirements

### R1 Locked test contracts
**User story:** As a developer, I want test requirements fixed before Kiro writes code, so that Kiro cannot move the goalposts.
1. WHEN a contract is created THEN SensorKit SHALL store it as a draft that cannot be tested.
2. WHEN the developer approves a draft THEN SensorKit SHALL record its SHA-256 in an append-only ledger and make the file read-only.
3. WHEN a locked contract's file no longer matches its ledger hash THEN SensorKit SHALL refuse to run it.
4. WHEN requirements change after locking THEN SensorKit SHALL create a new version and SHALL keep earlier versions and results unchanged.
5. IF a requirement names a metric the app's measurement type does not produce THEN SensorKit SHALL reject the contract.

### R2 Camera measurement
**User story:** As a developer, I want real-world units from a phone camera, so that results mean centimetres and seconds.
1. SensorKit SHALL map image pixels to centimetres using four reference ArUco markers at known positions.
2. For `planar_motion`, SensorKit SHALL report distance, lateral drift and heading change of an object marker between rest before and rest after the run.
3. For `light_timing`, SensorKit SHALL report per-light exclusive on-durations, overlap time and whether the observed sequence matches the expected one.
4. Every metric SHALL carry an uncertainty.
5. IF reference or object markers are missing, the camera moved, or the frame rate is too low THEN the measurement SHALL be marked invalid with the reason.

### R3 Independent verdict
**User story:** As a developer, I want Python, not the agent, to decide whether a test passed.
1. SensorKit SHALL return PASS only when every measurement interval (value ± uncertainty) lies inside its allowed range.
2. SensorKit SHALL return FAIL when any valid measurement interval lies wholly outside its range.
3. Otherwise, or when evidence is invalid, SensorKit SHALL return INCONCLUSIVE.
4. WHEN the behaviour was never observed on valid evidence THEN the requirement SHALL fail.

### R4 Firmware identity
1. SensorKit SHALL compute a firmware hash from the sketch and device library and embed it in every build.
2. WHEN the device's reported hash differs from the current source THEN `run_physical_test` SHALL refuse to run.
3. WHEN the source changed since the last build THEN `upload_firmware` SHALL refuse to upload.

### R5 Firmware intent vs observation
1. Devices SHALL log what the firmware believes it is doing (`sk_log`).
2. Results SHALL show each firmware event next to what the camera saw at that time.

### R6 Evidence
1. Each run SHALL be stored once in its own folder with result JSON, samples and images, and SHALL never be overwritten.

### R7 Kiro integration
1. SensorKit SHALL expose its functions as MCP tools.
2. SensorKit SHALL be installable as a Kiro Power.
3. Hooks SHALL block agent writes to contracts, evidence and the verdict code.

### R8 Virtual hardware
1. The virtual rig SHALL run each app's unchanged `app_logic.h`, simulate the physical result and render camera frames with real markers.
2. The virtual rig SHALL speak the same device and camera protocols as real hardware.

### R9 Safety
1. `stop_test` SHALL stop the hardware immediately; any error during a run SHALL send a stop.
2. Firmware SHALL bound every run (`MAX_DRIVE_MS`, `MAX_CYCLES`).
