# Devpost submission: SensorKit (Skeleton Crew)

Copy the sections below into the Devpost form. The text follows the video
script. Its numbers (65 cm forward, 20 cm right) match the recorded runs in
`docs/KIRO_CHAT_RUN_LOG.md`, which are virtual-rig runs. If the video shows the
real car with different numbers, use the real numbers in both places.

---

## Submission checklist

| Requirement | Status | Where |
|---|---|---|
| Category: Skeleton Crew | choose in the form | |
| Public GitHub repo | remote is `github.com/mumtiowo/sensorkit`; make sure it is **public** | |
| Open source license visible in About | `LICENSE` is MIT; check GitHub shows "MIT license" in About | `LICENSE` |
| `/.kiro` at the root, not gitignored | yes: specs, hooks, steering, agents, settings | `.kiro/` |
| 2 separate folders for 2 apps | yes | `apps/phantom-getaway`, `apps/haunted-crossing` |
| All source, assets, instructions | yes: README quick start, hardware test plan, marker specs | `README.md`, `docs/HARDWARE_TEST_PLAN.md` |
| URL to working app | `https://mumtiowo.github.io/sensorkit/tryout/` (interactive replay, works in any browser). Enable it once: GitHub → Settings → Pages → Deploy from branch `main`, folder `/docs`. Full local run: README "Quick start" | `docs/tryout/` |
| Text description | below | |
| Demo video < 3 min, public on YouTube, real device, no copyrighted music | TODO(team) | |
| How Kiro was used | `docs/KIRO_USAGE.md` | |
| Do not commit `compinfo.txt` or the build-guide docx | both are excluded in `.git/info/exclude` | |
| Guard hook switched back **on** before the final commit | currently on | `.kiro/hooks/sensorkit-guard-protected.json` |

**Notes for judges (private field):** No login needed. Run the virtual rig:
`pip install -e ".[dev]"`, `python -m sensorkit sim`, `python -m sensorkit dashboard`,
then `python scripts/virtual_e2e.py` (about 80 s) or ask Kiro in the IDE:
*"Use SensorKit to make Phantom Getaway drive 100 cm into the garage."*
Requires Python 3.10+ and g++ (on Windows, MSYS2/MinGW).

---

## Text description

### SensorKit: Kiro writes the firmware. The camera decides whether it works.

**The problem.** Developers can vibe code software, but hardware still takes
hours of manual testing, calibration and debugging. Kiro can write thousands of
lines of hardware code, yet it cannot tell whether a physical motor actually
moves, because Kiro lives inside our laptops while hardware exists outside. The
code compiles, runs and prints "ARRIVED" while the robot stops in the wrong
place, so the developer becomes the agent's eyes: filming tests, measuring with
a tape, and explaining the failure in words.

**What SensorKit does.** A phone camera watches the bench. Printed ArUco
markers turn pixels into centimetres. SensorKit measures what the hardware
physically did and returns **PASS**, **FAIL** or **INCONCLUSIVE** against test
requirements the developer locked before any code was written. Kiro calls
SensorKit through MCP, reads what its firmware believed next to what the camera
saw, fixes the code and reruns the **same** locked test. Kiro never grades its
own work.

**Who it is for.** Makers, students, robotics developers and embedded engineers
who use Kiro to write ESP32 / Arduino firmware and need proof that it works on
the bench.

**The skeleton.**
- Locked test contracts: approved by the developer, hashed into an append-only
  ledger, refused if edited.
- Camera measurement with uncertainty: PASS only when the whole `value ± uncertainty`
  interval is inside the limit; unreliable evidence gives INCONCLUSIVE, never a guess.
- Firmware identity: a test refuses to run if the board runs older code than the source.
- Evidence for every run: start and end images, a path overlay or timeline, raw samples.
- Motor calibration from camera measurements.
- 12 ready-to-use measures covering robot cars, robotic arms, servos,
  displays and more (two used by our apps, ten tested on synthetic camera data).
- A virtual rig that runs the real firmware logic against simulated physics, so
  anyone can try the loop without boards.
- A browser dashboard with the live camera, approvals, results and a STOP button.

**Two apps on one unchanged skeleton.** Kiro wrote the firmware for both.
- **Phantom Getaway** (`apps/phantom-getaway`), an ESP32 robot car. We ask Kiro
  to make the car drive 100 cm into a garage. Kiro drafts a test for our
  approval, generates the firmware, compiles it and uploads it. First run:
  FAIL. The firmware says "ARRIVED", but the camera measures 65 cm forward and
  20 cm to the right. Our `hardware-fixer` agent diagnoses the failure, runs a
  calibration that finds the right motor slower, corrects `app_config.h`, and
  reruns the locked tests: PASS at 100 cm and at 60 cm, without a tape measure
  or trial-and-error tuning.
- **Haunted Crossing** (`apps/haunted-crossing`), an ESP32 traffic light. We ask
  Kiro to build a traffic light with precise colour timings: green 5 s, yellow
  2 s, red 5 s. The firmware reports green, but the camera sees red and yellow,
  the inverse of every phase. Kiro identifies the reversed (active-low) LED
  behaviour, corrects one line, and the same test passes.

**How we used Kiro.** Steering sets the testing rules. Three hooks enforce them
(protect the grader, compile on save, block untested "done"). A 15-tool MCP
server gives Kiro 15 tools to observe, program, test and calibrate hardware.
Specs pin down every guarantee of the core and both apps, and their acceptance
criteria become the locked tests. Eight property-based tests prove camera noise
cannot flip a verdict. A custom `hardware-fixer` agent diagnoses failures, fixes
firmware and reruns locked tests, and must ask before anything moves. A Kiro
Power with three skills installs it all, and a virtual rig lets anyone test
without hardware. Full write-up: `docs/KIRO_USAGE.md`.

**What's next.** Real-hardware validation of the ten new measures, a serial
transport for boards without Wi-Fi (Arduino Uno, RP2040, STM32), non-camera
instruments (microphone, current sensor), and stimulus devices for
input-driven hardware such as thermostats.

---

## How the project covers each judging criterion

| Criterion | What to point at |
|---|---|
| **Potential Impact** | A real, common problem (agents cannot see hardware). A named audience. Cheap tools: a phone, printed markers, an ESP32. The virtual rig makes it usable with no hardware. 12 measures cover most hackathon hardware. |
| **Technological Implementation** | All Kiro features with a reason each: steering for rules, hooks for enforcement, MCP for physical access, specs that become test contracts, PBT for verdict correctness, a permission-limited custom agent, a Power with skills. Experiments: the guard hook false-positive and fix, the firmware-hash catch, spec vs chat comparison. |
| **Design** | One coherent loop from one sentence to PASS. Dashboard with live camera, approvals, results, STOP. Evidence images a human can read. Clear verdict language (PASS / FAIL / INCONCLUSIVE with a `next_step`). Safety: approvals before motion, time limits, stop on error. |
| **Innovation** | The camera is the test oracle and the agent cannot grade itself. ArUco markers + homography + MCP + a hash-locked contract ledger is an unusual combination. The same firmware logic runs on the board and in a physics simulation. |
| **Presentation** | The video shows the real FAIL → fix → PASS on both devices, with the firmware's belief next to the camera's measurement. |
