---
inclusion: always
---
# SensorKit product context

SensorKit is a reusable physical test framework (Kiroween 2026, Skeleton Crew).
It solves one problem: firmware can compile, run and report success while the
hardware does the wrong thing. SensorKit gives Kiro a camera-based way to see
what the hardware physically did, so Kiro can fix the code from evidence.

The core loop we must always protect:

Kiro writes firmware -> hardware runs it -> SensorKit measures with the camera ->
SensorKit (not Kiro) decides PASS / FAIL / INCONCLUSIVE -> Kiro fixes the code ->
the SAME locked test runs again.

Two applications prove the skeleton is reusable without modifying it:
- `apps/phantom-getaway` - robot car, measures position and heading (`planar_motion`).
- `apps/haunted-crossing` - traffic light, measures LED timing (`light_timing`).

Users: makers, students and robotics developers who use Kiro to write
ESP32/Arduino firmware and need proof that it works on the bench.
