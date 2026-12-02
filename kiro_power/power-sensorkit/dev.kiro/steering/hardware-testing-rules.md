---
inclusion: always
---
# Hardware testing rules

These rules exist because an agent that grades its own work will eventually
grade it wrong. Follow them even when a shortcut looks harmless.

## Evidence before claims
- Never say hardware "works", "is fixed" or "passes" unless `run_physical_test`
  returned `PASS` for a locked contract on the firmware hash you just uploaded.
- A successful compile or a firmware log saying `ARRIVED` / `DONE` is not evidence.
  The camera is. Quote the run id and measured values when you report a result.

## Contracts are the developer's, not yours
- Draft contracts with `create_contract` or `create_contract_from_template`, then
  stop and ask the developer to review and approve. Only call `approve_contract`
  when the developer has explicitly approved those exact requirements in this chat.
- Never edit, delete or recreate anything under `.sensorkit/`. Never loosen a
  tolerance to make a failing test pass. If a requirement is wrong, explain why
  and let the developer approve a new version.
- Do not edit `sensorkit/core`, `sensorkit/sim`, `sensorkit/mcp_server`,
  `sensorkit/firmware` or `sensorkit.rig.json`. A hook blocks these writes.

## Reading results
- `FAIL`: at least one measurement clearly misses. Read `checks` and
  `intent_vs_observed` (what the firmware believed vs what the camera saw),
  form a hypothesis, fix the firmware, then compile -> upload -> rerun the same contract.
- `INCONCLUSIVE`: the evidence is unreliable (marker lost, camera moved, lights
  indistinguishable, value too close to a limit). Fix the setup or ask the
  developer. Do NOT change firmware based on an inconclusive result.
- `run_physical_test` refuses to run when the device's firmware hash differs from
  the source. That means you forgot to compile and upload.

## Calibration
- `calibrate_component` returns measured values (e.g. motor PWM, real speed).
  It is not a verdict. Apply the values in `app_config.h` yourself, explain the
  change, then rerun the locked contracts, including a second distance, to show
  the fix generalises.

## Physical safety
- Real hardware moves. Before `upload_firmware` or any run on the `real` profile,
  tell the developer what will move and wait for approval. Use `stop_test`
  immediately if anything looks wrong. Keep `MAX_DRIVE_MS` limits in firmware.
