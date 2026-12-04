# In-chat SensorKit loop: Phantom Getaway on the virtual rig

First run of the full loop from inside a Kiro IDE chat, using the `sensorkit`
MCP server from `.kiro/settings/mcp.json`. Date: 3 December 2026 (GMT+6).
Guard hook: on (`SENSORKIT_UNLOCK_CORE` not set). Rig profile: `virtual`.

## What happened

| Step | Tool | Result |
|---|---|---|
| 1 | `rig_status` | device reachable, markers 0–4 visible, car at (15.1, 35.0) cm, heading −0.02° |
| 2 | `create_contract_from_template` ×2 | drafts `pg-drive-100` v1 and `pg-drive-60` v1 |
| 3 | (chat) | Kiro stopped and asked for approval; the developer replied "approved mumtio" |
| 4 | `approve_contract` ×2 | locked: `pg-drive-100` sha256 `8d454da7…`, `pg-drive-60` sha256 `925f61d4…` |
| 5 | `compile_firmware`, `upload_firmware` | first draft, firmware `3f7c5c499727` (PWM 180/180, `CM_PER_SECOND 50`) |
| 6 | `run_physical_test pg-drive-100` | **FAIL**, run `20261203-001305`: distance 66.8 ± 1.5 cm, sideways −20.7 cm, heading −34.8°. Firmware logged `ARRIVED` at 2.0 s; the camera saw the car 65 cm along and 19.5 cm to the right |
| 7 | `calibrate_component drive` | run `20261203-001329`: at PWM 200 left wheel 44.4 cm/s, right 39.6 cm/s; suggested `LEFT_PWM 165`, `RIGHT_PWM 180`, `CM_PER_SECOND 34.77`, `START_COMP_MS 65` |
| 8 | file edit | Kiro applied the values to `app_config.h` with comments citing both run IDs |
| 9 | `compile_firmware`, `upload_firmware` | firmware `ccb670b289e6` |
| 10 | `run_physical_test pg-drive-100` | **PASS**, run `20261203-001508`: 99.9 cm, sideways +1.0 cm, heading +1.4° |
| 11 | `run_physical_test pg-drive-60` | **PASS**, run `20261203-001520`: 59.9 cm, sideways +0.2 cm, heading +0.5° |

Afterwards `app_config.h` was restored to the first draft so the recorded demo
can find the same bug again.

## Observations for the Kiro usage write-up

- **Steering worked.** "Run the SensorKit loop" was not treated as approval.
  Kiro drafted both contracts, showed the requirements table and waited until
  the developer approved them by name.
- **The `next_step` text in tool results guided the agent.** After FAIL the
  result said to fix `app_logic.h` / `app_config.h` and rerun the same contract;
  after calibration it said calibration is not a verdict.
- **`intent_vs_observed` gave the diagnosis.** Firmware believed it arrived at
  2.0 s while the camera showed the car short and curving right. That pointed at
  two separate causes: a wrong speed constant and unequal motors.
- **Firmware hashes caught an ordering mistake.** Kiro issued the file edit and
  `compile_firmware` in the same batch, so the compile read the old file and
  reported the old hash `3f7c5c499727`. Kiro noticed the hash had not changed,
  checked the source hash (`ccb670b289e6`), recompiled, and only then uploaded.
  Without hashes this would have tested the old firmware and reported a
  misleading result. Lesson: edit, then compile, as separate steps.
- **PostFileSave hook fired.** `sensorkit-firmware-check` compiled the edited
  firmware on save (build time 00:13:56 matches the edit).
- **Guard hook** was active but nothing in this run tried to write a protected
  path, so it did not need to block anything.
- **Stop hook** (`sensorkit-evidence-reminder`) is expected to fire after the
  firmware is restored, because the restored first draft only has a FAIL run.
  That is correct: the restored code really is untested-to-pass.
  It fired on every following turn, which is correct but repetitive.

# In-chat SensorKit loop: Haunted Crossing on the virtual rig

Same session, guard hook on, rig profile `virtual`.

| Step | Tool | Result |
|---|---|---|
| 1 | `rig_status` | markers 0–3 visible; all three lights read brightness ~254 with no firmware flashed (first hint of an active-low module) |
| 2 | `create_contract_from_template` | draft `hc-one-cycle` v1 |
| 3 | `compile_firmware`, `upload_firmware` | first draft `adac8647e94d` (`LED_ACTIVE_LOW 0`), uploaded while waiting for approval (no test run) |
| 4 | (chat) | Kiro asked for approval; the developer replied "approved" |
| 5 | `approve_contract` | locked, sha256 `494127d8…` |
| 6 | `run_physical_test` | **FAIL**, run `20261203-002027`: no single light was ever seen alone; two lights on together for 12.0 s; sequence wrong |
| 7 | diagnosis | `intent_vs_observed`: GREEN → camera saw red+yellow, YELLOW → red+green, RED → yellow+green. Every phase is the exact inverse, so timing logic is right and the LED polarity is wrong |
| 8 | file edit, then compile, then upload (separate steps) | `LED_ACTIVE_LOW 1`, firmware `9acee2f8aeb4` |
| 9 | `run_physical_test` | **PASS**, run `20261203-002130`: green 5.04 s, yellow 2.02 s, red 4.95 s, overlap 0 s, order correct; every firmware phase matched the camera |

Afterwards `app_config.h` was restored to the first draft for the demo.

Observations:
- The diagnosis came only from `intent_vs_observed`. The per-light durations were all
  "never observed", which alone would not have explained the bug.
- Applying the lesson from the car run, the edit and the compile were done as separate
  steps; the hash changed as expected on the first try.
- The developer's approval said "approved" without a name; Kiro used the name given for the
  earlier contracts in the same chat ("mumtio").

# The hardware-fixer custom agent runs both loops (virtual rig)

4 December 2026 (GMT+6), Kiro IDE. The `hardware-fixer` custom agent
(`.kiro/agents/hardware-fixer.json`) ran each loop as its own agent, in
parallel, against the contracts locked on 3 December (`pg-drive-100` v1,
`pg-drive-60` v1, `hc-one-cycle` v1). Rig profile: `virtual`. Guard hook: on.
The agent did not create or approve any contract and edited only `app_config.h`.

## Phantom Getaway

| Step | Result |
|---|---|
| upload first draft | firmware `3f7c5c499727` |
| `run_physical_test pg-drive-100` | **FAIL**, run `20261204-190602`: distance 66.8 cm, sideways -20.7 cm, heading -34.8°. Firmware logged `ARRIVED` at 2.0 s; the camera saw 65.9 cm along and 20.1 cm to the right |
| hypothesis | "The right wheel turns slower than the left at equal PWM, so the car curved right. The firmware also assumed 50 cm/s, so it stopped after 2.0 s at about 66 cm." |
| `calibrate_component drive` | run `20261204-190621`: at PWM 200 left 44.3 cm/s, right 39.5 cm/s; suggested `LEFT_PWM 165`, `RIGHT_PWM 180`, `CM_PER_SECOND 34.6`, `START_COMP_MS 58` |
| edit, then compile (separate steps) | firmware `4dce62eb36ec`, comment cites both run ids |
| `run_physical_test pg-drive-100` | **PASS**, run `20261204-190700`: 100.1 cm, sideways +0.9 cm, heading +1.5° |
| `run_physical_test pg-drive-60` | **PASS**, run `20261204-190714`: 60.0 cm, sideways +0.2 cm, heading +0.5° |

## Haunted Crossing

| Step | Result |
|---|---|
| `rig_status` | all three lights read ~254 brightness with nothing running |
| upload first draft | firmware `adac8647e94d` |
| `run_physical_test hc-one-cycle` | **FAIL**, run `20261204-190622`: GREEN -> camera saw red+yellow, YELLOW -> red+green, RED -> yellow+green; overlap 12 s |
| hypothesis | "The camera saw the exact inverse of every phase, and all lights were lit at idle: the LED module is active-low." |
| edit, then compile | `LED_ACTIVE_LOW 1`, firmware `a1897fee30dc` |
| `run_physical_test hc-one-cycle` | **PASS**, run `20261204-190714`: green 5.06 s, yellow 1.95 s, red 4.99 s, overlap 0 s, order correct |

Observations:
- The agent's permissions held: it could only write app firmware, and its
  tools to upload, run and calibrate were the ones its config marks "ask".
- Both agents applied the lesson from the first loop: edit and compile as
  separate steps, then check that the firmware hash changed before uploading.
- Afterwards both `app_config.h` files were restored to the first draft, so
  `scripts/virtual_e2e.py` and the demo start from the same bugs.
