# How we used Kiro to build SensorKit

SensorKit is built **for** Kiro and **with** Kiro. Kiro wrote the code: the
SensorKit core, the virtual rig, the dashboard, and the firmware for both apps
and every example. The idea only works if the agent that writes firmware cannot
also grade it, so we used each Kiro feature to separate those two roles: Kiro
writes and fixes code, a camera and Python decide whether it worked.



---

## Kiro IDE, CLI, Web, Crew

We built SensorKit in the **Kiro IDE**. The full physical test loop ran inside
a Kiro IDE chat, using the SensorKit MCP server from `.kiro/settings/mcp.json`
(`docs/KIRO_CHAT_RUN_LOG.md`). The IDE mattered for three things:

- the **Agent Hooks panel**, where we switch the guard hook off on purpose to
  change the skeleton, and back on afterwards;
- the **MCP panel**, which shows SensorKit's 15 tools and asks for approval
  before any tool that moves hardware;
- the **custom agent picker**, where `hardware-fixer` appears next to the
  default agent (it also shows up as a sub-agent Kiro can delegate to).

We used only the Kiro IDE; we did not try Kiro CLI, Web or Crew for this
project. The IDE's panels (hooks, MCP approvals, agent picker) were the
features we relied on most, so it was the natural fit.

---

## Custom agents

`.kiro/agents/hardware-fixer.json` is a Kiro agent with a narrow job and narrow
permissions:

| It may | It must ask first | It can never |
|---|---|---|
| edit `apps/*/firmware/**` and `apps/*/contracts/**` | `approve_contract` (lock a test) | write `.sensorkit/` (locked tests, ledger, evidence) |
| read the rig, camera, contracts, results | `upload_firmware` (flash the board) | write `sensorkit/**` (the measuring and judging code) |
| compile, and press stop | `run_physical_test` (hardware moves) | write the rig profile or the hooks |
| run `pytest` and `sensorkit observe` | `calibrate_component` (motors drive) | |

Its prompt is the whole loop in one paragraph: check the rig, run the locked
contract, on FAIL read `intent_vs_observed` and state one physical hypothesis,
edit `app_logic.h` / `app_config.h`, compile, upload, rerun the **same**
contract, and for motor drift calibrate and then also test a second distance.

**Impact:** the default agent follows our rules because steering asks it to.
`hardware-fixer` follows them because its permissions leave no other option.

**How it ran:** `hardware-fixer` diagnosed and fixed both apps on its own
(`docs/KIRO_CHAT_RUN_LOG.md`). For Phantom Getaway it read the FAIL (66.8 cm,
20.7 cm to the right; the firmware logged ARRIVED at 2.0 s), stated the cause
("the right wheel turns slower; the firmware assumed 50 cm/s"), ran the
calibration, applied `LEFT_PWM 165`, `CM_PER_SECOND 34.6`, `START_COMP_MS 58`,
and passed the same locked tests at 100.1 cm and 60.0 cm. For Haunted Crossing
it saw the camera report the inverse of every phase, set `LED_ACTIVE_LOW 1`, and
passed. We ran the two apps as two `hardware-fixer` agents in parallel, each
editing only its own app's firmware. (The first loop, on 3 December, ran
with the default agent under the same steering and hooks.)

---

## Agent hooks

Steering is advice; an agent under pressure can ignore advice. So the rules
that protect the verdict are hooks (`.kiro/hooks/`):

| Hook | Trigger | What it does |
|---|---|---|
| `sensorkit-guard-protected` | **PreToolUse** | Blocks agent writes to `.sensorkit/` (locked contracts, ledger, evidence), `sensorkit/core` (measure and verdict code), `sensorkit/sim`, `sensorkit/mcp_server`, `sensorkit/dashboard`, `sensorkit/firmware`, `sensorkit.rig.json` and the hooks themselves. |
| `sensorkit-firmware-check` | **PostFileSave** on `apps/*/firmware/*` and `examples/*/firmware/*` | Compiles the firmware for the virtual rig on every save and reports errors at once. Reminds the agent that compiling is not testing. |
| `sensorkit-evidence-reminder` | **Stop** | If an app's current firmware hash has no PASS run, keeps the agent working once, so it either runs the locked test or tells the developer plainly that the code is untested. |

**Workflows automated:** compile-on-save removed the manual compile step after
every edit. The Stop hook removed the step where a human checks whether the
agent's "fixed it" was ever tested.

**What we learned from using them:**
- The guard first blocked us from writing our own handoff document, because
  the document *mentioned* protected folders. We changed it to check only the
  target path of file tools (`tests/test_guard_hook.py`).
- For shell commands it still blocks any command that combines a protected
  path with a write-like symbol. In a later session it blocked a harmless
  read command because a regex in it contained `>`. We kept that trade-off:
  a false block costs one retry, a missed write could fake a verdict.
- Changing the skeleton on purpose is an explicit human act: switch the guard
  off in the Agent Hooks panel (or start Kiro with `SENSORKIT_UNLOCK_CORE=1`),
  make the change, switch it back on. We did exactly this to add the
  measurement catalogue.
- The Stop hook fired after every turn while the repo's firmware had only FAIL
  runs. That is correct (the code really is untested to PASS here) but
  repetitive in long chats.
- Contract hashes are the last line of defence: even an edit that slipped past
  the hook makes `run_physical_test` refuse the contract.

---

## Spec-driven development

`.kiro/specs/` holds three specs:

- **`sensorkit-core`**: `requirements.md` (R1-R9 in EARS form: *WHEN ... THEN
  SensorKit SHALL ...*: locked contracts, camera measurement, independent
  verdict, firmware identity, intent vs observation, evidence, Kiro
  integration, virtual hardware, safety), `design.md` (data flow, a decision
  table with the alternatives we rejected, uncertainty model, and correctness
  properties P1-P4), and `tasks.md` (17 tasks, each traced to a requirement,
  a file and a test).
- **`phantom-getaway`** and **`haunted-crossing`**: requirements and tasks per
  app (for example *the 100 cm drive SHALL end within ±5 cm*; *green SHALL
  stay on 5.0 ± 0.3 s*).

**How we used the specs:** we built the first version of the skeleton quickly
in a Kiro chat, then wrote these specs in the same session to pin down what it
must guarantee. Writing them turned loose ideas into checkable rules: every
requirement got an EARS acceptance criterion, every design decision a rejected
alternative, and every task a file and a test. Since then the specs are the
reference we work against: the two app specs' acceptance criteria are exactly
the physical test contracts (the spec says "100 ± 5 cm",
`apps/phantom-getaway/contracts/drive-100.json` locks it, and the camera checks
it), the design's correctness properties are the property-based tests, and
the open tasks (core task 17, Phantom Getaway tasks 5-7) tracked the move to
real hardware.

**Compared with vibe coding:** we later added the 10-measure catalogue
(`sensorkit/core/measures/`) in a Kiro chat with no spec. The ground-truth
tests then caught three bugs of the same kind on their first run:
`joint_angle`, `actuation` and `tilt_balance` read a raw marker coordinate where
they meant the computed angle or distance. The lesson we took: chat is fast
for a first version, and a spec plus tests named for each requirement is what
makes it trustworthy. For the catalogue we wrote the tests
(`tests/test_measures.py`) and the documentation (`docs/MEASURES.md`) afterwards.

---

## Steering docs

`.kiro/steering/` has five files. Four are always included (`hardware-testing-rules`,
`product`, `structure`, `tech`); `firmware-conventions` is `fileMatch`-included
only when Kiro edits app firmware, so it does not cost context the rest of the time.

`hardware-testing-rules.md` sets five rules:
1. **Evidence before claims:** never say hardware works without a PASS run id
   on the firmware hash just uploaded; a compile or an `ARRIVED` log is not evidence.
2. **Contracts are the developer's:** Kiro drafts, then stops; it approves only
   after the developer approves those exact requirements in the chat.
3. **Reading results:** FAIL means fix the firmware; INCONCLUSIVE means fix the
   setup and do *not* change firmware.
4. **Calibration** gives measured values, not a verdict; apply them and rerun,
   including a second distance.
5. **Physical safety:** say what will move and wait before any upload or run.

**What we observed** (`docs/KIRO_CHAT_RUN_LOG.md`): "run the SensorKit loop"
was not treated as approval. Kiro drafted both contracts, showed the
requirement table and waited until the developer approved by name. It quoted
run ids and measured values in every report.

**The strategy that made the biggest difference:** putting guidance where the
agent reads it at the moment it decides. Every `run_physical_test` result
carries a `next_step`: after FAIL *"fix app_logic.h / app_config.h, compile,
upload and run this same locked contract again; do not change the contract"*,
after INCONCLUSIVE *"fix the measurement problem; do not change firmware"*.
Steering sets the rules once; `next_step` repeats the relevant one exactly when
Kiro needs it.

---

## MCP

Without MCP, Kiro can read and write files but cannot see or touch the bench.
`sensorkit/mcp_server/server.py` gives it **15 tools**:

| Job | Tools |
|---|---|
| See the bench | `rig_status`, `observe_scene`, `list_sensorkit_apps` |
| Agree the test | `create_contract_from_template`, `create_contract`, `approve_contract`, `list_contracts`, `get_contract` |
| Build and flash | `compile_firmware`, `upload_firmware` |
| Test and fix | `run_physical_test`, `get_test_result`, `list_test_results`, `calibrate_component`, `stop_test` |

Read-only tools carry `read_only_hint` and are auto-approved in `mcp.json`;
tools that move hardware carry `open_world_hint` and always ask.

**What MCP made possible:**
- **`intent_vs_observed`.** Every result pairs what the firmware logged with what
  the camera saw at that moment. For the car: *firmware logged ARRIVED at 2.0 s;
  the camera saw it 65 cm along and 19.5 cm to the right*, which pointed at two
  causes, a guessed speed constant and unequal motors. For the traffic light:
  *firmware says GREEN, camera sees red + yellow*, in every phase, which can
  only mean the LED module is active-low. Kiro forms a physical hypothesis
  from data instead of guessing.
- **One call replaces the manual test.** `run_physical_test` records the camera,
  runs the board, measures in cm and seconds, judges, and stores evidence
  images. `calibrate_component` drives the car at two powers, measures each
  wheel, and suggests `LEFT_PWM`, `RIGHT_PWM`, `CM_PER_SECOND` and `START_COMP_MS`.
- **Firmware hashes caught a real agent mistake.** Kiro issued a file edit and
  `compile_firmware` in the same batch, so the compile read the old file and
  reported the old hash `3f7c5c499727`. Kiro noticed the hash had not changed,
  checked the source hash, recompiled, and only then uploaded. Without hashes
  it would have tested the old code and reported a misleading result.

---

## Property-based testing

We used Hypothesis for the rules where a mistake would silently produce a
wrong verdict, taken from the design's correctness properties:

| Property | Test |
|---|---|
| P1 PASS implies the whole `value ± uncertainty` interval is inside the allowed range | `tests/test_verdict.py` |
| P2 More measurement uncertainty can never flip PASS to FAIL or back; it can only move towards INCONCLUSIVE | `tests/test_verdict.py` |
| P3 Overall verdict: any FAIL gives FAIL, else any INCONCLUSIVE gives INCONCLUSIVE, else PASS | `tests/test_verdict.py` |
| P4 Light-state segments are contiguous, cover the recording and never repeat | `tests/test_measurement.py` |
| Path projection: distance is never negative, progress stays on the path, a point on the path is at distance 0 | `tests/test_measures.py` |
| Liquid level equals the filled rows exactly | `tests/test_measures.py` |
| Every 7-segment number decodes back to itself | `tests/test_measures.py` |
| Pure LED colours within 8° of a palette hue get the right name | `tests/test_measures.py` |

P2 is the requirement a unit test cannot really cover: it is a claim about
*every* value, tolerance and amount of noise. It is what lets us say a noisy
phone camera cannot turn a near-miss into a PASS.

PBT has not caught a bug in SensorKit so far: every property passed from its
first run. Bugs we did hit were caught by the ground-truth tests on rendered
frames (see the spec section). The properties are there as a guard: anyone who
changes the verdict or measurement code later, Kiro included, cannot break
these rules without a counter-example showing exactly which value breaks them.

---

## Kiro Powers

We packaged SensorKit itself as a Power, `kiro_power/power-sensorkit`, so any
developer can add it to Kiro from GitHub (Powers → Add Custom Power → Import
from folder). It bundles:
- the SensorKit MCP server (`mcp.json`);
- the steering rules (`hardware-testing-rules`, `firmware-conventions`);
- three skills: `physical-test-loop` (the write → test → fix → retest loop),
  `add-hardware-app` (choose one of the 12 measures, scaffold firmware, scene
  and contracts), and `real-hardware-setup` (moving from the virtual rig to boards).

**Third-party tooling** we combined that Kiro could not use on its own:
OpenCV ArUco markers (pixels to centimetres), Arduino CLI (ESP32 builds),
Android IP Webcam (the phone as a camera), Hypothesis (PBT), the MCP Python SDK,
and Tesseract OCR (reading OLED/LCD text).

We did not install any third-party Powers; SensorKit's own Power is the one we
built and use. The expertise it bundles (the test loop, adding an app, moving
to real boards) is ours, packaged so other developers get it in one step.

---

## Virtual hardware as Kiro's feedback loop

`sensorkit/sim` runs each app's real `app_logic.h`, compiled for the PC, against
simulated physics (the virtual car's right motor is 11% weaker; the virtual LED
module is active-low) and renders camera frames with real ArUco markers that go
through the same detection code as a phone. `scripts/virtual_e2e.py` drives the
real MCP server over stdio exactly as Kiro does. Kiro could iterate on the
whole loop before any board was built, and judges can run it without hardware.
