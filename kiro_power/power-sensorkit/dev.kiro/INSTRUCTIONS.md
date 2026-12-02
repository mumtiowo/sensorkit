# SensorKit

SensorKit lets you test firmware against the physical world. A phone camera
watches the hardware, SensorKit measures what happened in centimetres and
seconds, and Python returns PASS, FAIL or INCONCLUSIVE. You fix the code; you
never grade it.

## What it covers
- Locked test contracts the developer approves before you write code
- Compiling and uploading ESP32 firmware (Arduino CLI) or running it on the virtual rig
- Camera measurements: object position/heading (`planar_motion`) and LED timing (`light_timing`)
- Motor calibration from measured drives
- Evidence for every run: images, samples, and firmware intent vs what the camera saw

## Requirements
`pip install sensorkit` from the SensorKit repository (`pip install -e .`), a
workspace containing `sensorkit.rig.json`, and either the virtual rig
(`python -m sensorkit sim`) or real boards plus a phone camera.

## Where to start
- New to SensorKit: the `physical-test-loop` skill.
- New hardware project: the `add-hardware-app` skill.
- Moving from the virtual rig to real boards: the `real-hardware-setup` skill.
- Read `steering/hardware-testing-rules.md` before running any test.
