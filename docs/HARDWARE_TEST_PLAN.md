# Hardware test plan

The software has passed the full loop on virtual hardware. This plan moves it to
the real car and traffic light. Do the steps in order; each one isolates one
risk so a failure tells you what to fix.

## 0. Shopping list
- 2 × ESP32 dev boards (ESP32-WROOM DevKit, `esp32:esp32:esp32`)
- Car: 2 DC gear motors, L298N or TB6612FNG driver, battery pack, a power switch
- Traffic light: 3 LEDs + 220 Ω resistors, or a traffic-light LED module
- Phone with **IP Webcam** (Android) or any app serving `http://<ip>:8080/shot.jpg`;
  or DroidCam / USB webcam (use the camera index, e.g. `0`)
- A phone mount above the bench (the camera must not move during runs)
- Printed ArUco markers (step 2), tape measure

## 1. Wiring

**Car** (`apps/phantom-getaway/firmware/phantom_getaway/phantom_getaway.ino`)

| Signal | ESP32 GPIO | L298N | TB6612FNG |
|---|---|---|---|
| left PWM | 25 | ENA (remove jumper) | PWMA |
| left dir | 26, 27 | IN1, IN2 | AIN1, AIN2 |
| right PWM | 33 | ENB (remove jumper) | PWMB |
| right dir | 32, 14 | IN3, IN4 | BIN1, BIN2 |
| | GND | GND (common with battery) | GND; STBY → 3.3 V |

If a wheel spins backwards, set `LEFT_REVERSED` / `RIGHT_REVERSED` in the `.ino`.

**Traffic light**: red → GPIO 25, yellow → 26, green → 27, each through 220 Ω to
the LED. Do **not** set `LED_ACTIVE_LOW` by hand: leaving it wrong for a
common-anode module is a real bug for Kiro to find.

## 2. Markers
Print DICT_4X4_50 markers (generate at https://chev.me/arucogen/, dictionary
"4x4 (50)"), keeping a white border:

| App | IDs | Size | Positions (cm, marker centre) |
|---|---|---|---|
| Phantom Getaway | 0, 1, 2, 3 | 10 cm | (0,0) (130,0) (130,70) (0,70) |
| Phantom Getaway car | 4 | 8 cm | on top of the car, marker top edge facing forward |
| Haunted Crossing | 0, 1, 2, 3 | 6 cm | (0,0) (40,0) (40,50) (0,50) around the light |

- x runs along the driving direction, y across it. Measure with tape; if your
  layout differs, edit `scene.reference_markers` in `sensorkit.app.json`
  **before** locking any contract.
- **Put the four corner markers at the same height as the car marker** (on blocks).
  Floor markers with a raised car marker cause parallax errors of several cm.
- Measure the light centres (cm in the same frame) and set
  `measurement.lights.*.center` in `apps/haunted-crossing/sensorkit.app.json`.

## 3. Toolchain and firmware
```powershell
arduino-cli core install esp32:esp32
$env:SENSORKIT_WIFI_SSID = "<network>"; $env:SENSORKIT_WIFI_PASSWORD = "<password>"
python -m sensorkit compile haunted-crossing --target esp32
python -m sensorkit upload haunted-crossing --target esp32 --port COM6
```
Without Wi-Fi variables the board starts an access point `haunted-crossing`
(password `sensorkit`) at `http://192.168.4.1`. The laptop and the phone then
need to join it. Credentials are written only to the gitignored `sk_generated.h`.

Check the serial monitor at 115200 baud: it prints the board's address. Then
`curl http://haunted-crossing.local/info` (or the IP). If `.local` does not
resolve on Windows, use the IP address in the rig profile.

## 4. Rig profile
Edit the `real` profile in `sensorkit.rig.json`: `device_url`, `camera`,
`upload_port`, then set `"active_profile": "real"` (or `$env:SENSORKIT_PROFILE="real"`).

## 5. Bring-up checks (no motion)
1. `python -m sensorkit observe haunted-crossing` → all 4 markers seen, no problems.
2. Serial monitor: `run 0 1 0 0` → the lights cycle. Confirms wiring.
3. Car on blocks, wheels in the air: serial `run 1 150 150 1000` → both wheels
   spin forward for 1 s. `stop` works.
4. **Accuracy check**: place the car at 3 taped positions; compare
   `python -m sensorkit observe phantom-getaway` `object_pose` with the tape.
   Error under 1–2 cm is good. If larger, fix marker heights/positions or raise
   `position_uncertainty_cm`.

## 6. The real loop (record this for the demo)
1. Open the dashboard (`python -m sensorkit dashboard`).
2. In Kiro (hardware-fixer agent): "Test Haunted Crossing with SensorKit."
   Approve the `hc-one-cycle` contract in the dashboard.
3. Expected: FAIL with "firmware says GREEN, camera saw red+yellow" if the
   module is active-low; Kiro sets `LED_ACTIVE_LOW 1` → PASS. If your LEDs are
   active-high it may PASS first time; break timing on purpose
   (e.g. `YELLOW_MS 1200`) to show a FAIL.
4. Car: place it on the start line. "Make Phantom Getaway drive 100 cm into the
   garage." Approve `pg-drive-100` and `pg-drive-60`. Expected: first run FAIL
   (equal PWM, guessed speed) → `calibrate_component` → Kiro edits
   `app_config.h` → PASS 100 cm → PASS 60 cm.
5. Between car runs, put the car back on the start line (the virtual rig does
   this automatically; on the bench a human does).

## 7. If something goes wrong
| Symptom | Likely cause |
|---|---|
| INCONCLUSIVE "reference marker not visible" | lighting glare, marker cut off, phone too close |
| INCONCLUSIVE "marker not visible after the car stopped" | car left the frame or crashed |
| "device runs firmware X but source is Y" | upload after every edit |
| lights FAIL with every light "never changed brightness" | light centres wrong in `sensorkit.app.json` |
| frame rate too low | lower IP Webcam resolution to 640×480, stay near the router |
| calibration "wheel did not speed up" | battery low, motor wire loose |
| distances consistently off by a few cm | marker height mismatch (see step 2) |
