"""Calibration: measure how a component really behaves and suggest corrected firmware values.

SensorKit computes the numbers; Kiro decides how to apply them in the code.

``differential_drive`` drives the car at two equal motor powers, estimates each
wheel's real speed from the camera (forward speed and turn rate), fits a line
speed = k * (pwm - deadband) per wheel, and suggests PWM values that make both
wheels match, plus the real speed and spin-up lag.
"""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import evidence, measurement
from .config import load_app
from .runner import capture_run, device_for, reset_scene


class CalibrationError(Exception):
    pass


def _ends(samples: list[tuple[float, float, float, float]], n: int = 2):
    head, tail = samples[:n], samples[-n:]

    def avg(group):
        t = float(np.mean([s[0] for s in group]))
        x = float(np.mean([s[1] for s in group]))
        y = float(np.mean([s[2] for s in group]))
        th = math.atan2(sum(math.sin(s[3]) for s in group), sum(math.cos(s[3]) for s in group))
        return t, x, y, th

    return avg(head), avg(tail)


def _arc(chord: float, dtheta: float) -> float:
    half = abs(dtheta) / 2.0
    return chord if half < 1e-6 else chord * half / math.sin(half)


def estimate_drive(samples, t_start: float, duration_s: float, track_cm: float, spinup_s: float = 0.45) -> dict[str, float]:
    """Steady-state forward speed, turn rate and per-wheel speeds from one constant-power drive."""
    window = [s for s in samples if t_start + spinup_s <= s[0] <= t_start + duration_s - 0.03]
    if len(window) < 4:
        raise CalibrationError("Too few camera samples during the steady part of the drive; use a longer duration.")
    (ta, xa, ya, tha), (tb, xb, yb, thb) = _ends(window)
    dt = tb - ta
    if dt <= 0:
        raise CalibrationError(
            "The camera frames of this drive carry no usable time span; check the camera frame rate."
        )
    dtheta = (thb - tha + math.pi) % (2 * math.pi) - math.pi
    speed = _arc(math.hypot(xb - xa, yb - ya), dtheta) / dt
    omega = dtheta / dt
    return {
        "speed_cm_s": speed,
        "turn_rate_deg_s": math.degrees(omega),
        "left_cm_s": speed - omega * track_cm / 2.0,
        "right_cm_s": speed + omega * track_cm / 2.0,
    }


def suggest_drive(drives: list[dict[str, Any]], base_pwm: int, track_cm: float) -> dict[str, Any]:
    if len(drives) != 2:
        raise CalibrationError(
            f"A differential_drive calibration fits a line through exactly two power levels, "
            f"got {len(drives)}. Set two distinct values in 'levels'."
        )
    (lo, hi) = sorted(drives, key=lambda d: d["pwm"])
    if hi["pwm"] == lo["pwm"]:
        raise CalibrationError(
            f"The two calibration levels are both {lo['pwm']}; 'levels' needs two distinct power values."
        )
    model = {}
    for wheel in ("left", "right"):
        k = (hi[f"{wheel}_cm_s"] - lo[f"{wheel}_cm_s"]) / (hi["pwm"] - lo["pwm"])
        if k <= 0:
            raise CalibrationError(f"The {wheel} wheel did not speed up with more power. Check wiring and battery.")
        model[wheel] = {"cm_s_per_pwm": k, "deadband_pwm": hi["pwm"] - hi[f"{wheel}_cm_s"] / k}

    def speed(wheel: str, pwm: float) -> float:
        return model[wheel]["cm_s_per_pwm"] * (pwm - model[wheel]["deadband_pwm"])

    target = min(speed("left", base_pwm), speed("right", base_pwm))
    pwm = {w: int(round(model[w]["deadband_pwm"] + target / model[w]["cm_s_per_pwm"])) for w in ("left", "right")}
    pwm = {w: max(0, min(255, p)) for w, p in pwm.items()}
    predicted = {w: speed(w, pwm[w]) for w in pwm}
    cm_per_second = (predicted["left"] + predicted["right"]) / 2.0
    residual_turn = math.degrees((predicted["right"] - predicted["left"]) / track_cm)
    lag_s = float(np.mean([d["lag_s"] for d in drives]))
    return {
        "suggested_config": {
            "LEFT_PWM": pwm["left"],
            "RIGHT_PWM": pwm["right"],
            "CM_PER_SECOND": round(cm_per_second, 2),
            "START_COMP_MS": max(0, int(round(lag_s * 1000))),
        },
        "model": {
            w: {k: round(v, 4) for k, v in model[w].items()} for w in model
        },
        "predicted_turn_rate_deg_s": round(residual_turn, 3),
        "spinup_lag_s": round(lag_s, 3),
    }


def _wait_for_start(root: Path, app: str, profile: str | None, start: dict[str, float], timeout_s: float) -> None:
    """Block until the camera sees the object back near its start pose and holding still."""
    from . import runner

    deadline = time.monotonic() + timeout_s
    stable_since = None
    while time.monotonic() < deadline:
        pose = runner.observe(root, app, profile, frames=3).get("object_pose")
        near = (
            pose is not None
            and math.hypot(pose["x_cm"] - start["x_cm"], pose["y_cm"] - start["y_cm"]) <= 5.0
            and abs((pose["heading_deg"] - start["heading_deg"] + 180) % 360 - 180) <= 10.0
        )
        if near:
            stable_since = stable_since or time.monotonic()
            if time.monotonic() - stable_since >= 1.5:
                return
        else:
            stable_since = None
        time.sleep(0.3)
    raise CalibrationError(
        f"Put the car back on the start line (x={start['x_cm']:.0f} cm, y={start['y_cm']:.0f} cm, facing forward) "
        f"within {timeout_s:.0f} s, then call calibrate_component again."
    )


def calibrate_component(root: Path, app: str, component: str, profile: str | None = None) -> dict[str, Any]:
    app_cfg = load_app(root, app)
    spec = (app_cfg.get("calibration") or {}).get(component)
    if not spec:
        available = sorted((app_cfg.get("calibration") or {}).keys())
        raise CalibrationError(f"{app} has no calibration for {component!r}. Available: {available or 'none'}")
    if spec.get("type") != "differential_drive":
        raise CalibrationError(f"Unsupported calibration type {spec.get('type')!r}")

    rig, entry, device = device_for(root, app, profile)
    cfg = app_cfg["measurement"]
    scene = app_cfg["scene"]
    track = float(spec["track_width_cm"])
    duration_ms = int(spec.get("duration_ms", 1500))
    drives = []
    first_start = None
    for pwm in spec.get("levels", [200, 150]):
        if not reset_scene(entry) and first_start is not None:
            # Real bench: a person puts the car back. Wait until the camera sees it there.
            _wait_for_start(root, app, profile, first_start, float(spec.get("return_timeout_s", 90)))
        run_args = {"mode": 1, "a": int(pwm), "b": int(pwm), "c": duration_ms}
        capture, _ = capture_run(
            device, entry["camera"], run_args,
            pre_roll_s=float(cfg.get("pre_roll_s", 0.8)), post_roll_s=float(cfg.get("post_roll_s", 1.0)),
            max_run_s=duration_ms / 1000.0 + 5, fps=float(entry.get("fps", 20)),
        )
        measured = measurement.measure(cfg, scene, capture)
        if not measured["valid"]:
            raise CalibrationError("Calibration drive could not be measured: " + " ".join(measured["problems"]))
        est = estimate_drive(measured["_samples"], capture.t_run_start, duration_ms / 1000.0, track)
        start, end = measured["details"]["start_pose"], measured["details"]["end_pose"]
        first_start = first_start or start
        chord = math.hypot(end["x_cm"] - start["x_cm"], end["y_cm"] - start["y_cm"])
        total_turn = math.radians(end["heading_deg"] - start["heading_deg"])
        travelled = _arc(chord, total_turn)
        est["lag_s"] = duration_ms / 1000.0 - travelled / est["speed_cm_s"]
        est["travelled_cm"] = travelled
        est["pwm"] = int(pwm)
        drives.append({k: round(v, 3) if isinstance(v, float) else v for k, v in est.items()})

    suggestion = suggest_drive(drives, int(spec.get("base_pwm", 180)), track)
    record = {
        "kind": "calibration",
        "app": app,
        "component": component,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "rig_profile": rig["name"],
        "firmware": {"device_hash": device.info().get("firmware_hash")},
        "drives": drives,
        **suggestion,
    }
    run_id = evidence.new_run_id("calibration", app)
    evidence.save_run(root, run_id, record, None)
    return {
        "run_id": run_id,
        "drives": drives,
        **suggestion,
        "next_step": (
            "Apply suggested_config to app_config.h (LEFT_PWM, RIGHT_PWM, CM_PER_SECOND, START_COMP_MS), "
            "then compile_firmware, upload_firmware and rerun the locked contracts. Calibration is not a verdict."
        ),
    }
