"""Accuracy benchmark: how close are SensorKit's camera measurements to the truth, and how often is a verdict wrong?

Renders camera frames with known ground truth on the virtual camera (real ArUco
markers, sensor noise, JPEG compression), runs SensorKit's real measurement and
verdict code, and compares. Synthetic frames, not real hardware.

  python scripts/benchmark_accuracy.py            # writes docs/BENCHMARK.md
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from sensorkit.core import verdict  # noqa: E402
from sensorkit.core.config import load_app  # noqa: E402
from sensorkit.core.measurement import Capture, measure  # noqa: E402
from sensorkit.sim.render import CarRenderer, LightRenderer  # noqa: E402

CAR_TRIALS, LIGHT_TRIALS, SEED = 60, 30, 2026
OUT = REPO / "docs" / "BENCHMARK.md"


def template(app: str, name: str) -> list[dict]:
    return json.loads((REPO / "apps" / app / "contracts" / f"{name}.json").read_text(encoding="utf-8"))["requirements"]


def truth_verdict(reqs: list[dict], truth: dict) -> str:
    for r in reqs:
        v = truth[r["metric"]]
        if "equals" in r:
            ok = bool(v) == r["equals"]
        elif "expected" in r:
            ok = abs(v - r["expected"]) <= r["tolerance"]
        else:
            ok = r.get("min", -math.inf) <= v <= r.get("max", math.inf)
        if not ok:
            return "FAIL"
    return "PASS"


def car_trial(rng, app, reqs):
    r = CarRenderer(app["scene"], 4, 8.0, garage=(115, 35, 26, 22), start=(15, 35), seed=int(rng.integers(1, 1e6)))
    start = (15.0, 35.0, 0.0)
    dist, lat, head = rng.uniform(80, 120), rng.uniform(-9, 9), rng.uniform(-18, 18)
    end = (start[0] + dist, start[1] + lat, math.radians(head))
    path = [start] * 18 + [(start[0] + k * dist, start[1] + k * lat, k * end[2]) for k in np.linspace(0, 1, 40)[1:]] + [end] * 26
    fps, t0 = 20.0, 100.0
    frames = [(t0 + i / fps, r.frame(p)) for i, p in enumerate(path)]
    cap = Capture(frames=frames, t_run_start=t0 + 17.5 / fps, t_run_end=t0 + 57 / fps)
    m = measure(app["measurement"], app["scene"], cap)
    truth = {"distance_cm": dist, "lateral_cm": lat, "heading_error_deg": head}
    errs = {k: (m["metrics"][k]["value"] - v) if m["valid"] else None for k, v in truth.items()}
    return errs, verdict.evaluate(reqs, m)["verdict"], truth_verdict(reqs, truth)


def light_trial(rng, app, reqs):
    r = LightRenderer(app["scene"], app["measurement"]["lights"], seed=int(rng.integers(1, 1e6)))
    g, y, rd = rng.uniform(4.4, 5.6), rng.uniform(1.5, 2.5), rng.uniform(4.4, 5.6)
    fps, t0, frames = 20.0, 50.0, []
    total = g + y + rd

    def lit(t):
        if 0 <= t < g:
            return {"green": True}
        if g <= t < g + y:
            return {"yellow": True}
        if g + y <= t < total:
            return {"red": True}
        return {}

    for i in range(int((total + 2) * fps)):
        t = i / fps - 1.0
        frames.append((t0 + t, r.frame(lit(t))))
    log = [{"t": 0, "e": "GREEN", "v": 0}, {"t": int(g * 1000), "e": "YELLOW", "v": 1}, {"t": int((g + y) * 1000), "e": "RED", "v": 2}, {"t": int(total * 1000), "e": "DONE", "v": 0}]
    cap = Capture(frames=frames, t_run_start=t0, t_run_end=t0 + total, device_log=log, run_args={"mode": 0, "a": 1})
    m = measure(app["measurement"], app["scene"], cap)
    truth = {"green_s": g, "yellow_s": y, "red_s": rd, "overlap_s": 0.0, "sequence_ok": True}
    errs = {k: (m["metrics"][k]["value"] - v) if m["valid"] and m["metrics"].get(k) else None for k, v in truth.items() if k.endswith("_s") and k != "overlap_s"}
    return errs, verdict.evaluate(reqs, m)["verdict"], truth_verdict(reqs, truth)


def summarise(rows):
    keys = rows[0][0].keys()
    stats = {}
    for k in keys:
        e = np.array([abs(r[0][k]) for r in rows if r[0][k] is not None])
        stats[k] = (float(np.mean(e)), float(np.percentile(e, 95)), float(np.max(e))) if len(e) else None
    counts = {"false_pass": 0, "false_fail": 0, "correct": 0, "inconclusive": 0}
    for _, got, want in rows:
        if got == "INCONCLUSIVE":
            counts["inconclusive"] += 1
        elif got == want:
            counts["correct"] += 1
        elif got == "PASS":
            counts["false_pass"] += 1
        else:
            counts["false_fail"] += 1
    return stats, counts


def main() -> None:
    rng = np.random.default_rng(SEED)
    started = time.monotonic()
    car_app, light_app = load_app(REPO, "phantom-getaway"), load_app(REPO, "haunted-crossing")
    car = [car_trial(rng, car_app, template("phantom-getaway", "drive-100")) for _ in range(CAR_TRIALS)]
    light = [light_trial(rng, light_app, template("haunted-crossing", "one-cycle")) for _ in range(LIGHT_TRIALS)]
    cs, cc = summarise(car)
    ls, lc = summarise(light)
    units = {"distance_cm": "cm", "lateral_cm": "cm", "heading_error_deg": "°", "green_s": "s", "yellow_s": "s", "red_s": "s"}

    def table(stats):
        lines = ["| Metric | Mean error | 95th percentile | Worst |", "|---|---|---|---|"]
        for k, v in stats.items():
            if v:
                lines.append(f"| `{k}` | {v[0]:.2f} {units[k]} | {v[1]:.2f} {units[k]} | {v[2]:.2f} {units[k]} |")
        return "\n".join(lines)

    def verdicts(c, n):
        return (f"| Verdict compared with the truth | Runs |\n|---|---|\n| Correct PASS or FAIL | {c['correct']} of {n} |\n"
                f"| INCONCLUSIVE (too close to a limit to call) | {c['inconclusive']} of {n} |\n"
                f"| **Wrong PASS** (hardware out of spec, SensorKit said PASS) | **{c['false_pass']} of {n}** |\n"
                f"| Wrong FAIL (hardware in spec, SensorKit said FAIL) | {c['false_fail']} of {n} |")

    md = f"""# Accuracy benchmark

`python scripts/benchmark_accuracy.py` renders camera frames with a known ground
truth on SensorKit's virtual camera (real ArUco markers, sensor noise, JPEG
compression), runs SensorKit's real measurement and verdict code, and compares.
These are **synthetic frames, not real hardware**: they test SensorKit's
measurement and verdict logic, not a real phone camera. Seed {SEED}, so every
number below is reproducible. Generated in {time.monotonic() - started:.0f} s.

## Phantom Getaway: {CAR_TRIALS} random drives, contract `pg-drive-100`

Each drive ends at a random distance (80 to 120 cm), sideways drift (-9 to 9 cm)
and heading (-18° to 18°), so some drives meet the contract and some do not.

{table(cs)}

{verdicts(cc, CAR_TRIALS)}

## Haunted Crossing: {LIGHT_TRIALS} random light cycles, contract `hc-one-cycle`

Each cycle has random durations: green and red 4.4 to 5.6 s, yellow 1.5 to 2.5 s.

{table(ls)}

{verdicts(lc, LIGHT_TRIALS)}

## Why there are INCONCLUSIVE results

SensorKit returns PASS only when the whole `value ± uncertainty` interval is
inside the limit, and FAIL only when it is wholly outside. A value within its
uncertainty of a limit is INCONCLUSIVE by design: the camera cannot honestly
decide it, so SensorKit does not guess.
"""
    OUT.write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
