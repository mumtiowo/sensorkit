# SensorKit: handoff for the hackathon submission

**Read this whole document before doing anything.** It is written for you (my
teammate) and for the AI agent you work with (Kiro or Claude). Section 14 has a
prompt you can paste into your agent.

- **Hackathon:** Kiroween 2026 (Devpost), category **Skeleton Crew**
- **Hard deadline:** **Friday 4 December 2026, 2:00 PM Pacific = Saturday 5 December, 4:00 AM Bangladesh time (GMT+6).** No extensions, no late submissions.
- **Our target:** submitted by **Friday 4 December, 11:00 PM GMT+6**, leaving five hours for upload problems.

---

## 1. What SensorKit is

Firmware can compile, run and print "ARRIVED" while the robot is stuck against
a wall. SensorKit lets Kiro see what the hardware physically did. A phone camera
watches the bench and SensorKit measures the result in centimetres and seconds.
Python then returns **PASS**, **FAIL** or **INCONCLUSIVE** against requirements
the developer locked before any code was written. Kiro reads the evidence, fixes
the firmware, and the same locked test runs again. Kiro never decides whether
its own code passed.

The one thing the demo must prove:

> Kiro writes code → real hardware fails → SensorKit measures the failure → Kiro fixes the code → the same locked test runs again on real hardware, until SensorKit returns PASS.

**Skeleton Crew** asks for one reusable skeleton and two distinct apps built on it:
- `apps/phantom-getaway`: a robot car that must drive 100 cm straight into a garage. SensorKit measures distance, sideways drift and heading.
- `apps/haunted-crossing`: a traffic light that must show green 5 s, yellow 2 s, red 5 s. SensorKit measures LED timing and order.

Both apps use `sensorkit/` without changing it.

---

## 2. Current status

### Done and verified
| Item | Evidence |
|---|---|
| Full software skeleton (`sensorkit/`) | all automated tests pass: `python -m pytest` |
| Full loop on **virtual hardware** through the real MCP server | `python scripts/virtual_e2e.py` prints `RESULT: ALL EXPECTATIONS MET` |
| Car: FAIL → calibrate → fix → PASS (virtual) | first draft 66.8 cm, 20.7 cm right, −34.8°; after fix 99.6 cm, 1.0 cm, 1.3°; 60 cm test 59.9 cm |
| Traffic light: FAIL → fix → PASS (virtual) | first draft: firmware says GREEN, camera sees red+yellow; after `LED_ACTIVE_LOW 1`: 5.05 / 1.96 / 4.99 s |
| Both apps compile for a **real ESP32** | Arduino CLI, ESP32 core 4.0.0, about 81% of flash each |
| Calibration waits for a person to put the real car back on the start line between drives | `tests/test_calibration.py` |
| Guard hook checks only the target path for file tools, so docs may mention protected folders | `tests/test_guard_hook.py` |
| `.kiro/`: steering, specs, hooks, custom agent | section 7 |
| Kiro Power package | `kiro_power/power-sensorkit` |
| README, MIT license, hardware test plan, Kiro usage write-up draft | `README.md`, `LICENSE`, `docs/` |

### Your tasks
| # | Task | Priority |
|---|---|---|
| T1 | Set up the repo on your machine and run the virtual rehearsal | Must |
| T2 | **Done.** Connect SensorKit to Kiro and run the loop **inside a Kiro chat**. Virtual rig on 3 Dec (`docs/KIRO_CHAT_RUN_LOG.md`); real car on 4 Dec with the `hardware-fixer` agent (README, "Real-hardware results") | Must |
| T3 | Build, wire and bring up the real car and traffic light. **Car done** (12 test runs and 4 calibration runs on 4 Dec). Traffic light still open: no Haunted Crossing runs are recorded | Must |
| T4 | Real FAIL → FIX → PASS on both apps. **Open:** the car's best run (`20261204-192503-test-pg-drive-60-3b61`) is INCONCLUSIVE, not PASS, and the two runs after the next one FAILED on sideways drift (−8.9 cm, −7.7 cm) | Must (at least one app) |
| T5 | Record and upload the demo video (under 3 min, public on YouTube) | Must |
| T6 | Push a public GitHub repo with `.kiro/` and the license visible | Must |
| T7 | Finish the Kiro usage write-up and the Devpost text | Must |
| T8 | Fill in and submit the Devpost form | Must |
| T9 | Blog post and social post for bonus prizes | Nice |

**Important:** the app firmware in the repo is **deliberately wrong**. The car
motors are at equal power 180/180 with a guessed speed (`CM_PER_SECOND 50`), and
the traffic light has `LED_ACTIVE_LOW 0`. Those are the bugs Kiro finds in the
demo. **Do not fix them by hand before recording.** The virtual rehearsal runs
in a temporary copy, so the repo stays in this first-draft state.

---

## 3. Timeline (GMT+6)

| When | What |
|---|---|
| Thu 3 Dec morning | T1, T2 on the virtual rig inside Kiro. Check hardware parts. |
| Thu 3 Dec afternoon/evening | T3: wire both boards, print markers, set up the camera, bring-up checks. Start T6 (push the repo). |
| Fri 4 Dec morning | T4: traffic light first (easier), then the car. Record raw footage as you go. |
| Fri 4 Dec afternoon | T5: edit and upload the video. T7: write-up. |
| Fri 4 Dec 6–11 PM | T8: submit. Then T9 if time remains. |
| **Sat 5 Dec 4:00 AM** | **Deadline.** |

If the car isn't reliable by **Friday 1 PM**, switch to the fallback in section 9.

---

## 4. Set up (T1)

### Requirements
- Windows, macOS or Linux with **Python 3.10+**
- A C++ compiler for the virtual rig: `g++` (on Windows, MSYS2 with `C:\msys64\mingw64\bin` on PATH)
- **Arduino CLI** for the real boards: https://docs.arduino.cc/arduino-cli/, then `arduino-cli core install esp32:esp32`. The first ESP32 compile takes about 6 minutes; later ones are faster.

### Commands
```powershell
git clone <our repo>      # or copy the folder
cd Seonsorkit
pip install -e ".[dev]"
python -m pytest                # all tests pass (about 100 s)
python scripts/virtual_e2e.py   # RESULT: ALL EXPECTATIONS MET
```

### Run the virtual bench by hand
```powershell
python -m sensorkit sim          # terminal 1: virtual ESP32s + virtual phone camera on port 8765
python -m sensorkit dashboard    # terminal 2: open http://127.0.0.1:8780
```

In PowerShell, a command can show exit code 1 when Python only wrote log lines
to stderr. Trust the printed `RESULT` line.

---

## 5. Kiro integration (T2)

### Connect Kiro to SensorKit
1. Copy `config/kiro-mcp.example.json` to `.kiro/settings/mcp.json`. Kiro's permission policy blocked me from writing that file, so it has to be done by hand. It contains no secrets.
2. Open the folder in Kiro IDE. In the MCP panel, `sensorkit` should show 15 tools.
3. Start the virtual rig and the dashboard (section 4).
4. In Kiro chat, pick the **hardware-fixer** custom agent (or the default agent) and say:
   > Use SensorKit to make Phantom Getaway drive 100 cm into the garage. Draft the contract from the drive-100 template and wait for my approval.
5. Approve the contract in the dashboard (Contracts → Review & approve) or tell Kiro "approved".
6. Let Kiro compile, upload, run, read the FAIL, calibrate, edit `app_config.h`, upload and rerun. Expect a PASS, then ask it to run `pg-drive-60` too.
7. Repeat for Haunted Crossing with the `one-cycle` template.
8. Afterwards, undo Kiro's firmware edits (`git checkout apps/`) so the demo starts from the first draft again. Delete the `.sensorkit` folder by hand if you want an empty results list.

**Record this screen session.** It's the best footage for the "Kiro in action" part of the video.

Note what happens, for the write-up:
- Does Kiro wait for your approval before `approve_contract`? It should.
- Does it quote run IDs and measured values when it reports results?
- Which hooks fire, and what did they say?

### Hooks: what they do and how to unlock
| Hook file (`.kiro/hooks/`) | Trigger | Effect |
|---|---|---|
| `sensorkit-guard-protected.json` | PreToolUse | Blocks agent writes to the `.sensorkit` folder, `sensorkit/core`, `sensorkit/sim`, `sensorkit/mcp_server`, `sensorkit/dashboard`, `sensorkit/firmware`, `sensorkit.rig.json` and the hook files. For file tools it checks only the target path. |
| `sensorkit-firmware-check.json` | PostFileSave on `apps/*/firmware/*` | Compiles the firmware for the virtual rig and reminds the agent that compiling is not testing. |
| `sensorkit-evidence-reminder.json` | Stop | If an app's current firmware has no PASS run, keeps the agent working once so it tests or says the firmware is untested. |

**To change the skeleton on purpose,** start Kiro from a terminal with the
unlock variable, then restart Kiro normally when done:
```powershell
$env:SENSORKIT_UNLOCK_CORE = "1"; kiro .
```
Or switch the guard hook off in the Kiro **Agent Hooks** panel and back on afterwards.
**Make sure the guard is ON when you record the demo.** Showing it block an edit
is good footage.

Known quirk: for shell commands, the guard blocks any command that mentions a
protected path together with a write-like symbol, including `2>&1` (it
contains `>`). Read evidence with plain commands such as
`Get-Content .sensorkit/runs/<id>/result.json`.

If your agent is **Claude Code** instead of Kiro, these hooks don't run. The same
rules still apply (section 10).

---

## 6. Real hardware (T3, T4)

The full procedure is in **`docs/HARDWARE_TEST_PLAN.md`**: wiring tables,
marker sizes and positions, camera setup, Wi-Fi, bring-up checks and
troubleshooting. Short version:

1. **Wire** the car (ESP32 GPIO 25/26/27 left motor, 33/32/14 right motor, L298N or TB6612FNG) and the light (red 25, yellow 26, green 27, each with a 220 Ω resistor). Put a physical power switch on the car.
2. **Print markers** (DICT_4X4_50, https://chev.me/arucogen/): car arena IDs 0–3 at 10 cm, car marker ID 4 at 8 cm with its top edge facing forward, traffic light IDs 0–3 at 6 cm.
3. **Corner markers must be at the same height as the car marker.** Raise them on blocks, or distances will be off by several cm.
4. **Measure real positions with a tape** and write them into `apps/<app>/sensorkit.app.json` (`scene.reference_markers`; for the light also `measurement.lights.*.center`). Do this **before** locking any contract.
5. **Camera:** Android IP Webcam (`http://<phone-ip>:8080/shot.jpg`), fixed overhead. Use 640×480 if the frame rate is low.
6. **Wi-Fi:** set `$env:SENSORKIT_WIFI_SSID` and `$env:SENSORKIT_WIFI_PASSWORD` before compiling. Without them the board makes its own access point (password `sensorkit`).
7. **Rig profile:** a human edits the `real` profile in `sensorkit.rig.json` (device URLs, camera URL, COM ports). The agent can't, because the guard protects it. Then set `"active_profile": "real"`, or `$env:SENSORKIT_PROFILE = "real"` in the terminal that starts Kiro.
8. **Bring-up, no motion:** `python -m sensorkit observe haunted-crossing` and `python -m sensorkit observe phantom-getaway` must show all markers and no problems.
9. **Accuracy check:** place the car at 3 taped positions and compare the `observe` output with the tape. Under 1–2 cm is good.
10. **Real loop:** traffic light first, then the car.

On real hardware, put the car back on the start line by hand before every test
run. During calibration, SensorKit waits (up to 90 s) until the camera sees the
car back at the start before the second drive.

---

## 7. Kiro features we use (for the write-up)

The full draft is in `docs/KIRO_USAGE.md`. Summary:

| Feature | Where | Why it matters |
|---|---|---|
| **MCP** | `sensorkit/mcp_server/server.py`, 15 tools | Gives Kiro eyes and hands on hardware; results show what the firmware believed next to what the camera saw |
| **Steering** | `.kiro/steering/` (5 files, one `fileMatch`) | No success claim without a PASS run ID; contracts belong to the developer; INCONCLUSIVE means fix the setup |
| **Hooks** | `.kiro/hooks/` (3) | Enforcement: the agent can't edit the code that grades it |
| **Specs** | `.kiro/specs/` (core + one per app) | EARS requirements, a design with correctness properties, tasks traced to tests |
| **Property-based tests** | `tests/test_verdict.py`, `tests/test_measurement.py` (Hypothesis) | Prove that more camera noise can never flip PASS to FAIL or back |
| **Custom agent** | `.kiro/agents/hardware-fixer.json` | Can only write app firmware; must ask before moving hardware |
| **Power** | `kiro_power/power-sensorkit` (3 skills) | Other developers install SensorKit into Kiro from GitHub |

**Add to the write-up after T2:** what actually happened in the Kiro chat
(quotes, screenshots, which hook fired). Also include the guard hook story: it
first blocked writing this handoff doc because the doc mentioned protected
folders, and we fixed it to check only target paths. Judges score "deep
understanding of Kiro features" and "experimentation", so real observations
beat claims.

---

## 8. Demo video (T5)

**Rules:** under 3 minutes (judges may stop at 3:00), public on YouTube, shows
the project **working on the real device**, no copyrighted music or third-party
trademarks. Use royalty-free music or none.

### Script (target 2:45)
| Time | Show | Say (roughly) |
|---|---|---|
| 0:00–0:15 | Car prints "ARRIVED" on serial but has stopped in the wrong place | "AI writes firmware that compiles, runs and reports success while the hardware does the wrong thing." |
| 0:15–0:30 | Bench: overhead phone, markers, car, traffic light | "SensorKit gives Kiro eyes. A phone camera measures what really happened, in centimetres and seconds." |
| 0:30–0:50 | Kiro drafts the contract; dashboard approval; "locked" with a hash | "Requirements are locked before Kiro writes code. Kiro can't change them, and a hook stops it editing the grader." |
| 0:50–1:25 | Real car run 1 → FAIL; overlay image with the curved path | "SensorKit says FAIL: 67 cm, 21 cm to the right. The firmware believed it arrived." (use your real numbers) |
| 1:25–1:50 | `calibrate_component`, Kiro edits `app_config.h`, uploads | "Kiro measures the motors, trims the faster one and re-uploads." |
| 1:50–2:10 | Same locked contract → PASS; then the 60 cm test → PASS | "Same test, now PASS. A second distance proves it generalises." |
| 2:10–2:35 | Traffic light: FAIL timeline (firmware vs camera) → fix → PASS | "Same skeleton, different app: timing instead of position." |
| 2:35–2:45 | Repo tree: `sensorkit/` + `apps/` + `.kiro/` | "One skeleton, any hardware a camera can see. SensorKit." |

Use the **real numbers** from your runs. Speed up waiting parts (2×–4×) and
label them "sped up". If any part has to be shown on the virtual rig, label it
"virtual rig". Never present virtual footage as real.

If your real LEDs are active-high, the traffic light may PASS on the first run.
Then break the timing on purpose before recording (for example
`YELLOW_MS 1200`) and say so in the video.

---

## 9. Fallback if the real car isn't reliable

The hardest part is getting the car to behave consistently, not the software.
- **First choice:** the real traffic light's full loop (FAIL → FIX → PASS), plus the real car's FAIL and calibration, with the car's PASS shown on the virtual rig and clearly labelled.
- A looser tolerance is allowed **only** as a new contract version that you approve. Say so in the video. Never edit a locked contract.
- If both boards fail, submit the virtual rig demo and say plainly that it's virtual. The rules ask for the project working on its device, so this is weaker, but faking real hardware would be far worse.

---

## 10. Rules for any AI agent working on this repo

1. **Don't fix the deliberate first-draft bugs** (car PWM 180/180, `CM_PER_SECOND 50`, `LED_ACTIVE_LOW 0`) except during a recorded SensorKit loop.
2. **Never edit or delete anything in the `.sensorkit` folder.** Never loosen a locked contract. Changed requirements mean a new version that the human approves.
3. **Don't call `approve_contract`** unless the human approved those exact requirements in the chat.
4. **Before anything moves on real hardware,** say what will move and wait for a yes. Use `stop_test` if anything looks wrong.
5. **No success claims without evidence:** quote the run ID, verdict and measured values from `run_physical_test`.
6. **Don't change the `sensorkit/` core** unless the human unlocked it for a specific task. After any core change, run `python -m pytest` and `python scripts/virtual_e2e.py`.
7. **Never write Wi-Fi passwords or other secrets into files.** Use environment variables. `sk_generated.h` is generated and gitignored.
8. **Keep `.kiro/` committed.** Don't add it or anything inside it to `.gitignore`. That can disqualify us.
9. **The submission text and video describe only what really happened.** Mark virtual footage as virtual.

---

## 11. GitHub and Devpost (T6, T7, T8)

### Before pushing
- [ ] Don't commit `compinfo.txt` (copied Devpost page text). Decide whether `SensorKit_Feasibility_and_Build_Guide.docx` goes into `docs/` or stays out.
- [ ] `.gitignore` already excludes the `.sensorkit` folder, `.tools/`, `sk_generated.h` and build output. Check that `git status` lists **no** `sk_generated.h` and no Wi-Fi credentials.
- [ ] `.kiro/` is included: steering, specs, hooks, agents.
- [ ] `python -m pytest` passes on a fresh clone.

### Push
```powershell
git init; git add .; git status   # review the list before committing
git commit -m "SensorKit: physical testing for Kiro"
git branch -M main
git remote add origin https://github.com/<user>/sensorkit.git
git push -u origin main
```
On GitHub: make the repo **public**, check the **MIT license** shows in the
About section, and add a description and topics (kiro, esp32, aruco, mcp, kiroween).

### Devpost form checklist
- [ ] Category: **Skeleton Crew**. Mention the two separate app folders `apps/phantom-getaway` and `apps/haunted-crossing`.
- [ ] Public GitHub URL
- [ ] "URL to working app": the GitHub URL. Judges can run the virtual rig without hardware (README quick start). Put any testing notes in the private judges field.
- [ ] Text description (draft below)
- [ ] YouTube URL (public, under 3 min)
- [ ] Kiro usage write-up (`docs/KIRO_USAGE.md` plus real observations from T2)
- [ ] Bonus: Best Student Project, only if **all** team members are students. Needs LinkedIn, student email, year and degree, and school for each member.
- [ ] Bonus: blog and social post URLs (section 12)

### Description draft (edit with your real results)
> **SensorKit: Kiro writes the firmware, the camera decides whether it works.**
> AI agents can write embedded code that compiles, runs and reports success while the hardware does the wrong thing. SensorKit is a Skeleton Crew framework that closes that gap. A phone camera watches the bench and ArUco markers turn pixels into centimetres. SensorKit measures what the hardware physically did and returns PASS, FAIL or INCONCLUSIVE against requirements the developer locked before any code was written. Kiro calls SensorKit through MCP, reads what its firmware believed next to what the camera saw, fixes the code and reruns the same locked test.
> Two apps prove the skeleton: **Phantom Getaway**, a robot car tested on distance, drift and heading, and **Haunted Crossing**, a traffic light tested on LED timing. Neither changes the core.
> Hooks stop the agent editing the grader, contracts are hash-locked, and property-based tests prove that measurement noise can never flip a verdict. A virtual rig runs the real firmware logic against simulated physics, so anyone can try the loop without boards.

---

## 12. Bonus prizes (T9, only after submitting)
- **Social Blitz:** a post on X, LinkedIn, IG or TikTok that **starts with** `#KiroweenHackathon26`. Share your favourite thing about Kiro and how it changed your approach, in your own words; the Kiro team judges AI-sounding posts lower. A short clip of the car going from FAIL to PASS works well. Add the link to the form.
- **Blog:** a public post on dev.to, Medium or Hashnode about building SensorKit with Kiro. It must say it was written for the Kiroween 2026 hackathon.
- Redeem any Kiro credit codes by **4 December**.

---

## 13. Quick reference

### Commands
| Command | Does |
|---|---|
| `python -m sensorkit sim` | virtual rig on port 8765 |
| `python -m sensorkit dashboard` | dashboard on port 8780 (live camera, approvals, results, STOP) |
| `python -m sensorkit observe <app>` | what the camera sees, no motion |
| `python -m sensorkit template <app> <template>` | draft a contract |
| `python -m sensorkit approve <id> --by <name>` | lock a contract (human only) |
| `python -m sensorkit compile <app> [--target esp32]` | build firmware |
| `python -m sensorkit upload <app> [--target esp32 --port COM5]` | upload firmware |
| `python -m sensorkit run <contract_id>` | run a locked test |
| `python -m sensorkit calibrate phantom-getaway drive` | motor calibration |
| `python -m sensorkit stop <app>` | emergency stop |
| `python -m pytest` | all tests |
| `python scripts/virtual_e2e.py` | narrated end-to-end rehearsal (about 80 s) |

### Contracts (templates in `apps/*/contracts/`)
| ID | Requirements |
|---|---|
| `pg-drive-100` | distance 100 ± 5 cm, sideways 0 ± 4 cm, heading 0 ± 8° |
| `pg-drive-60` | distance 60 ± 4 cm, sideways 0 ± 4 cm, heading 0 ± 8° |
| `hc-one-cycle` | green 5.0 ± 0.3 s, yellow 2.0 ± 0.3 s, red 5.0 ± 0.3 s, overlap ≤ 0.2 s, correct order |

### Where things are
```
sensorkit/core/        contract, camera, measurement, verdict, firmware, runner, calibration, evidence
sensorkit/mcp_server/  MCP tools Kiro calls
sensorkit/sim/         virtual rig
sensorkit/firmware/    ESP32 device library (HTTP /info /run /stop /status /log)
sensorkit/dashboard/   browser dashboard
apps/<app>/            sensorkit.app.json, contracts/, firmware/<sketch>/ (app_logic.h, app_config.h, .ino)
.kiro/                 steering, specs, hooks, agents
kiro_power/            installable Kiro Power
config/                example Kiro MCP config
docs/                  HARDWARE_TEST_PLAN.md, KIRO_USAGE.md, this file
.sensorkit/            local results and locked contracts (gitignored; never edit)
```

### Verdicts
- **PASS:** every measurement, including its uncertainty, is inside the allowed range.
- **FAIL:** at least one valid measurement is clearly outside. Fix the firmware.
- **INCONCLUSIVE:** the evidence is unreliable (marker lost, camera moved, value too close to a limit). Fix the setup, **not** the firmware.

---

## 14. Prompt to paste into your agent

> You are helping finish SensorKit for the Kiroween 2026 hackathon (deadline 4 Dec 2026, 2:00 PM Pacific). First read `docs/HANDOFF.md` completely, then `README.md`, `docs/HARDWARE_TEST_PLAN.md` and `.kiro/steering/hardware-testing-rules.md`. Follow the rules in section 10 of the handoff at all times. Then tell me: (1) which handoff tasks (T1–T9) you can do now, (2) what you need from me (hardware, credentials, approvals), and (3) the first task you suggest. Don't change any code until I agree. Never fix the deliberate first-draft firmware bugs outside a recorded SensorKit loop, and never present virtual results as real hardware results.
