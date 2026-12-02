---
name: real-hardware-setup
description: Move a SensorKit app from the virtual rig to a real ESP32 and phone camera
---

# Real hardware setup

## Step 1: Toolchain
- Arduino CLI with the ESP32 core: `arduino-cli core install esp32:esp32`
- Verify: `python -m sensorkit compile <app> --target esp32`

## Step 2: Wi-Fi
The developer sets `SENSORKIT_WIFI_SSID` and `SENSORKIT_WIFI_PASSWORD` before
compiling. Without them the board starts its own access point named after the app
(password `sensorkit`, address http://192.168.4.1). Never write credentials into files.

## Step 3: Camera
Phone app such as IP Webcam serving `http://<phone-ip>:8080/shot.jpg`, or a USB /
DroidCam webcam index (`0`). Mount the phone overhead, fixed. All four reference
markers and the object marker must be visible (`observe_scene`).

## Step 4: Rig profile
The developer edits the `real` profile in `sensorkit.rig.json` (device URL,
camera, upload port) and sets `"active_profile": "real"`.

## Step 5: Accuracy check
Place the object at three positions measured with a tape. Compare `observe_scene`
`object_pose` with the tape. If the error exceeds `position_uncertainty_cm`, tell
the developer to raise it in `sensorkit.app.json` before locking contracts.

## Step 6: Run the loop
Use the `physical-test-loop` skill. Real runs move hardware: confirm before each one.
