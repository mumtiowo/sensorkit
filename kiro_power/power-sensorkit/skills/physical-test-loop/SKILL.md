---
name: physical-test-loop
description: Run the SensorKit write -> test -> fix -> retest loop for an app on real or virtual hardware
---

# Physical test loop

## Step 1: Check the rig
Call `rig_status(app)`. Continue only if the device is reachable and
`camera.markers_seen` contains every reference marker plus the object marker.
If not, tell the developer exactly which marker is missing.

## Step 2: Agree the contract
Call `create_contract_from_template(app, template)` or `create_contract(...)`.
Show the developer the requirements table (metric, expected, tolerance) and ask
them to approve. Only after an explicit yes, call `approve_contract` with their name.

## Step 3: Build and upload
`compile_firmware(app)` then `upload_firmware(app)`. On real hardware, first say
what will move and wait for approval.

## Step 4: Test
`run_physical_test(contract_id)`. Report the verdict, run id and each measured value.

## Step 5: Fix from evidence (on FAIL)
1. Compare `intent_vs_observed`: where does the firmware's belief diverge from the camera?
2. State one physical hypothesis (e.g. "right motor is weaker", "LED module is active-low").
3. For motor drift or wrong distance, call `calibrate_component(app, "drive")` and apply
   `suggested_config` to `app_config.h`.
4. Edit only `app_logic.h` / `app_config.h`, then repeat Steps 3-4 with the SAME contract.

## Step 6: Prove it generalises
After a PASS, run a second contract (for the car, `pg-drive-60`). Report both run ids.

On INCONCLUSIVE, fix the camera setup and rerun; do not change firmware.
