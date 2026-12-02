# How Kiro is used in SensorKit

SensorKit is built for Kiro and with Kiro. The idea only works if the agent
that writes firmware cannot also grade it, so most Kiro features here are used
to separate those two roles.

## MCP: the agent's eyes and hands
`sensorkit/mcp_server/server.py` exposes 15 tools: `rig_status`,
`observe_scene`, `create_contract(_from_template)`, `approve_contract`,
`compile_firmware`, `upload_firmware`, `run_physical_test`, `get_test_result`,
`list_test_results`, `calibrate_component`, `stop_test` and read-only listings.
Results include `intent_vs_observed`: what the firmware logged next to what the
camera saw at the same moment. That pairing is what lets Kiro form a physical
hypothesis ("firmware says GREEN, camera sees red and yellow, so the module is
active-low") instead of guessing. Without MCP, Kiro has no way to observe the
physical world at all.

Read-only tools are annotated `read_only_hint`; tools that move hardware are
`open_world_hint` and are not auto-approved.

## Steering: the testing rules
`.kiro/steering/hardware-testing-rules.md` (always included) sets the rules
that matter most: no success claims without a PASS run id on the uploaded
firmware hash, contracts belong to the developer, INCONCLUSIVE means fix the
setup and not the firmware, and safety before motion.
`firmware-conventions.md` is `fileMatch`-included only when editing app
firmware and keeps `app_logic.h` pure C++ so the virtual rig can run it.

## Hooks: enforcement, not advice
Steering cannot guarantee behaviour, so hooks enforce it:
- **PreToolUse `sensorkit-guard-protected`** blocks writes to `.sensorkit/`
  (contracts, ledger, evidence), the verdict and measurement code, the rig
  profile and the hooks themselves. Tested in `tests/test_guard_hook.py`.
- **PostFileSave `sensorkit-firmware-check`** compiles app firmware for the
  virtual rig on every save and reminds the agent that compiling is not testing.
- **Stop `sensorkit-evidence-reminder`** keeps the agent working once if the
  current firmware of any app has no PASS run, so it either tests or says the
  firmware is untested.

Contract hashes are the last line: even a change that bypasses the hook makes
`run_physical_test` refuse the contract.

## Specs
`.kiro/specs/sensorkit-core` holds requirements (EARS style), a design with the
decision table and correctness properties, and tasks traced to code and tests.
`phantom-getaway` and `haunted-crossing` have their own specs. Physical test
contracts are the hardware equivalent of acceptance criteria: the spec says
"100 ± 5 cm", the contract locks it, and the camera checks it.

## Property-based testing
`tests/test_verdict.py` and `tests/test_measurement.py` use Hypothesis for the
rules where a mistake would silently produce wrong verdicts:
- PASS implies the whole uncertainty interval is inside the allowed range.
- More measurement uncertainty can never flip PASS to FAIL or back.
- The overall verdict combination rule.
- Light-state segments are contiguous, cover the recording and never repeat.

## Custom agent
`.kiro/agents/hardware-fixer.json` can write only app firmware and contract
templates, is denied writes to protected paths, and must ask before
`approve_contract`, `upload_firmware`, `run_physical_test` and
`calibrate_component`.

## Power
`kiro_power/power-sensorkit` packages the MCP server, the steering rules and
three skills (`physical-test-loop`, `add-hardware-app`, `real-hardware-setup`)
so another developer can install SensorKit into Kiro from GitHub.

## Virtual hardware as a Kiro feedback loop
`scripts/virtual_e2e.py` drives the real MCP server over stdio exactly as Kiro
does, against the virtual rig, so the whole loop is testable without boards.
