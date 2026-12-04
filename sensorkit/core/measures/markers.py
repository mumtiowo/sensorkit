"""Ready-to-use measures built on ArUco marker tracking.

All of them map image pixels to centimetres with the four reference markers,
exactly like ``planar_motion``:

* ``joint_angle``      servos, robot arms, pan-tilt mounts, grippers
* ``path_follow``      line followers, maze robots
* ``tilt_balance``     self-balancing and walking robots (side camera)
* ``linear_position``  3D printer / CNC carriages, camera sliders, plotters
* ``actuation``        solenoids, locks, gates, relays with a visible moving part
* ``zone_check``       sorters, conveyors, pick-and-place
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .. import evidence_draw as draw
from ..camera import marker_pose
from ..measure_base import (
    Capture,
    MeasureType,
    _circular_median,
    _metric,
    _wrap,
    log_windows,
    nearest,
    position_uncertainty,
    register,
    settled,
    start_plane,
    track_marker,
)

# ---------------------------------------------------------------- shared


def _rest(samples, capture: Capture, settle: float):
    pre = [s for s in samples if s[0] < capture.t_run_start]
    post = [s for s in samples if s[0] > capture.t_run_end + settle]
    return pre, post


def _coverage(detections, samples, t_from: float, t_to: float) -> float:
    frames = [d for d in detections if t_from <= d[0] <= t_to]
    seen = [s for s in samples if t_from <= s[0] <= t_to]
    return len(seen) / len(frames) if frames else 0.0


def _median_xy(samples) -> tuple[float, float]:
    return float(np.median([s[1] for s in samples])), float(np.median([s[2] for s in samples]))


def _require_marker(result, pre, post, label: str, need_post: bool = True) -> bool:
    if len(pre) < 2:
        result["problems"].append(f"The {label} marker was not visible before the run started.")
    if need_post and len(post) < 2:
        result["problems"].append(f"The {label} marker was not visible after the run (it may have left the camera view).")
    return not result["problems"]


def _event_ticks(capture: Capture):
    return [(capture.t_run_start + e["t"] / 1000.0, e["e"]) for e in capture.device_log]


def _series_samples(measurement: dict[str, Any], columns: list[str]):
    samples = measurement.get("_samples") or []
    if not samples:
        return columns, []
    t0 = samples[0][0]
    rows = [[f"{s[0] - t0:.3f}"] + [("" if v is None else f"{v:.3f}") for v in s[1:]] for s in samples]
    return columns, rows


def _observe_marker(cfg, plane, detections, label: str):
    mid = int(cfg["marker_id"])
    poses = [marker_pose(d[mid], plane) for d in detections if mid in d]
    if not poses:
        return None, {"problems": [f"The {label} marker {mid} is not visible."]}
    x = float(np.median([p[0] for p in poses]))
    y = float(np.median([p[1] for p in poses]))
    th = _circular_median([p[2] for p in poses])
    return (x, y, th), {"object_pose": {"x_cm": round(x, 2), "y_cm": round(y, 2), "heading_deg": round(math.degrees(th), 2)}}


def _step_errors(capture: Capture, samples, value_of, target_event: str, scale: float, settle: float):
    """Per firmware step: the target it logged and where the camera saw the hardware settle."""
    steps = []
    for event, t_from, t_to in log_windows(capture, {target_event}, settle):
        tail = settled(samples, t_from, t_to)
        observed = float(np.median([value_of(s) for s in tail])) if tail else None
        target = float(event["v"]) * scale
        steps.append(
            {
                "t_s": round(event["t"] / 1000.0, 3),
                "target": target,
                "observed": observed,
                "error": None if observed is None else observed - target,
                "_window": (t_from, t_to),
            }
        )
    return steps


def _step_metrics(steps, u: float, unit: str, prefix: str) -> dict[str, Any]:
    errors = [s["error"] for s in steps if s["error"] is not None]
    metrics = {
        f"max_{prefix}_error_{unit}": _metric(max(abs(e) for e in errors), u, unit) if errors else None,
        f"mean_{prefix}_error_{unit}": _metric(float(np.mean([abs(e) for e in errors])), u, unit) if errors else None,
        "steps_seen": _metric(len(errors), 0.0, "count"),
    }
    groups: dict[float, list[float]] = {}
    for s in steps:
        if s["observed"] is not None:
            groups.setdefault(round(s["target"], 3), []).append(s["observed"])
    spreads = [max(v) - min(v) for v in groups.values() if len(v) >= 2]
    metrics[f"repeatability_{unit}"] = _metric(max(spreads), u * math.sqrt(2), unit) if spreads else None
    return metrics


def _step_intents(steps, event: str, unit: str):
    return [
        {
            "t_s": s["t_s"],
            "firmware_event": event,
            "firmware_value": round(s["target"], 3),
            "camera_saw": {f"settled_{unit}": None if s["observed"] is None else round(s["observed"], 2)},
            f"error_{unit}": None if s["error"] is None else round(s["error"], 2),
        }
        for s in steps
    ]


# ---------------------------------------------------------------- joint_angle

JOINT_METRICS = {
    "start_angle_deg": "deg",
    "final_angle_deg": "deg",
    "sweep_deg": "deg",
    "min_angle_deg": "deg",
    "max_angle_deg": "deg",
    "overshoot_deg": "deg",
    "settle_time_s": "s",
    "max_step_error_deg": "deg",
    "mean_step_error_deg": "deg",
    "repeatability_deg": "deg",
    "steps_seen": "count",
}


def _joint_metrics(cfg):
    return dict(JOINT_METRICS)


def _pivot(cfg, detections, plane):
    if "pivot_marker_id" in cfg:
        pid = int(cfg["pivot_marker_id"])
        poses = [marker_pose(d[pid], plane) for _, d, _ in detections if pid in d]
        if not poses:
            return None
        return float(np.median([p[0] for p in poses])), float(np.median([p[1] for p in poses]))
    px, py = cfg["pivot"]
    return float(px), float(py)


def measure_joint_angle(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    result, detections, images, plane, stats = start_plane("joint_angle", cfg, scene, capture, JOINT_METRICS)
    if plane is None:
        return result
    marker_id = int(cfg["marker_id"])
    raw = track_marker(detections, plane, marker_id)
    pivot = _pivot(cfg, detections, plane)
    if pivot is None:
        result["problems"].append(f"The pivot marker {cfg['pivot_marker_id']} was never visible.")
        return result
    settle = float(cfg.get("settle_s", 0.4))
    pre, post = _rest(raw, capture, settle)
    if not _require_marker(result, pre, post, "arm"):
        return result
    zero = math.radians(float(cfg.get("zero_deg", 0.0)))
    sign = -1.0 if str(cfg.get("direction", "ccw")).lower() == "cw" else 1.0
    radius = float(np.median([math.hypot(s[1] - pivot[0], s[2] - pivot[1]) for s in raw]))
    if radius < 2.0:
        result["problems"].append(f"The arm marker is only {radius:.1f} cm from the pivot; put it further out on the arm.")
        return result
    angles = np.array([sign * _wrap(math.atan2(s[2] - pivot[1], s[1] - pivot[0]) - zero) for s in raw])
    angles = np.degrees(np.unwrap(angles))
    samples = [(s[0], float(a)) for s, a in zip(raw, angles)]
    result["_samples"] = samples

    pos_u = position_uncertainty(cfg, plane, pre)
    u = float(cfg.get("angle_uncertainty_deg", 1.0)) + math.degrees(pos_u / radius)
    in_run = [s for s in samples if capture.t_run_start <= s[0] <= capture.t_run_end + settle]
    coverage = _coverage(detections, raw, capture.t_run_start, capture.t_run_end + settle)
    if coverage < 0.5:
        result["warnings"].append(f"The arm marker was only detected in {coverage:.0%} of frames while moving.")
    pre_angles = [a for t, a in samples if t < capture.t_run_start]
    post_angles = [a for t, a in samples if t > capture.t_run_end + settle]
    start = float(np.median(pre_angles[-5:]))
    final = float(np.median(post_angles))
    moving = [s[1] for s in in_run] or [final]
    sweep = final - start
    overshoot = max(0.0, (max(moving) - final) if sweep >= 0 else (final - min(moving)))

    commands = [e for e in capture.device_log if e["e"] == cfg.get("target_event", "TARGET")]
    t_cmd = capture.t_run_start + (commands[-1]["t"] / 1000.0 if commands else 0.0)
    band = float(cfg.get("settle_band_deg", 2.0))
    outside = [s[0] for s in samples if s[0] >= t_cmd and abs(s[1] - final) > band]
    settle_time = (max(outside) - t_cmd) if outside else 0.0

    steps = _step_errors(capture, samples, lambda s: s[1], cfg.get("target_event", "TARGET"), 1.0, settle)
    result["metrics"] = {
        "start_angle_deg": _metric(start, u, "deg"),
        "final_angle_deg": _metric(final, u, "deg"),
        "sweep_deg": _metric(sweep, u * math.sqrt(2), "deg"),
        "min_angle_deg": _metric(min(moving), u, "deg"),
        "max_angle_deg": _metric(max(moving), u, "deg"),
        "overshoot_deg": _metric(overshoot, u, "deg"),
        "settle_time_s": _metric(settle_time, 2 * stats["median_interval_s"], "s"),
        **_step_metrics(steps, u, "deg", "step"),
    }
    result["details"].update(
        {
            "pivot_cm": [round(pivot[0], 2), round(pivot[1], 2)],
            "arm_radius_cm": round(radius, 2),
            "marker_coverage_during_motion": round(coverage, 3),
            "steps": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items() if not k.startswith("_")} for s in steps],
            "angle_sign": "positive = counter-clockwise from zero_deg" if sign > 0 else "positive = clockwise from zero_deg",
        }
    )
    result["_steps"] = steps
    result["intent_vs_observed"] = _step_intents(steps, cfg.get("target_event", "TARGET"), "deg")
    result["valid"] = True
    return result


def _joint_images(measurement, record, verdict):
    samples = measurement.get("_samples") or []
    steps = [(s["_window"][0], s["_window"][1], s["target"]) for s in measurement.get("_steps", [])]
    title = draw.metric_text(measurement, [("final_angle_deg", "final"), ("max_step_error_deg", "max err")], verdict)
    chart = draw.series_chart(title, verdict, [s[0] for s in samples], {"camera angle": [s[1] for s in samples]}, "deg", steps=steps)
    return {"timeline.png": chart}


def _joint_observe(cfg, scene, plane, detections, images):
    pose, out = _observe_marker(cfg, plane, detections, "arm")
    if pose is None:
        return out
    wrapped = [(0.0, d, None) for d in detections]
    pivot = _pivot(cfg, wrapped, plane)
    if pivot is None:
        out.setdefault("problems", []).append("The pivot marker is not visible.")
        return out
    sign = -1.0 if str(cfg.get("direction", "ccw")).lower() == "cw" else 1.0
    angle = sign * _wrap(math.atan2(pose[1] - pivot[1], pose[0] - pivot[0]) - math.radians(float(cfg.get("zero_deg", 0.0))))
    out["joint"] = {"angle_deg": round(math.degrees(angle), 2), "radius_cm": round(math.hypot(pose[0] - pivot[0], pose[1] - pivot[1]), 2)}
    return out


register(
    MeasureType(
        name="joint_angle",
        summary="Angle of an arm around a pivot: final angle, sweep, overshoot, settle time and error at each commanded step.",
        used_for="servos, robot arms, pan-tilt mounts, grippers",
        metrics=_joint_metrics,
        measure=measure_joint_angle,
        images=_joint_images,
        samples=lambda m: _series_samples(m, ["t_s", "angle_deg"]),
        observe=_joint_observe,
        summary_details=("steps", "pivot_cm", "arm_radius_cm"),
    )
)


# ---------------------------------------------------------------- path_follow

PATH_METRICS = {
    "max_deviation_cm": "cm",
    "mean_deviation_cm": "cm",
    "completion_pct": "%",
    "reached_end": "bool",
    "lap_time_s": "s",
    "off_path_s": "s",
    "final_distance_to_end_cm": "cm",
}


def _path_metrics(cfg):
    return dict(PATH_METRICS)


def project_on_path(point, path: np.ndarray) -> tuple[float, float]:
    """(distance from the polyline, arc length of the closest point along it), both in cm."""
    p = np.asarray(point, dtype=float)
    best_d, best_s, walked = math.inf, 0.0, 0.0
    for a, b in zip(path[:-1], path[1:]):
        ab = b - a
        length = float(np.linalg.norm(ab))
        if length < 1e-9:
            continue
        k = float(np.clip((p - a) @ ab / (length * length), 0.0, 1.0))
        closest = a + k * ab
        d = float(np.linalg.norm(p - closest))
        if d < best_d:
            best_d, best_s = d, walked + k * length
        walked += length
    return best_d, best_s


def measure_path_follow(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    result, detections, images, plane, stats = start_plane("path_follow", cfg, scene, capture, PATH_METRICS)
    if plane is None:
        return result
    path = np.asarray(cfg["path"], dtype=float)
    if len(path) < 2:
        result["problems"].append("The scene path needs at least two points.")
        return result
    total = float(np.sum(np.linalg.norm(np.diff(path, axis=0), axis=1)))
    raw = track_marker(detections, plane, int(cfg["marker_id"]))
    settle = float(cfg.get("settle_s", 0.4))
    pre, post = _rest(raw, capture, settle)
    if not _require_marker(result, pre, post, "robot", need_post=False):
        return result
    t_end = capture.t_run_end + settle
    coverage = _coverage(detections, raw, capture.t_run_start, t_end)
    result["details"]["marker_coverage_during_motion"] = round(coverage, 3)
    if coverage < 0.5:
        result["problems"].append(f"The robot marker was only detected in {coverage:.0%} of frames while moving, too few to follow its path.")
        return result

    samples = []
    for t, x, y, th in raw:
        d, s = project_on_path((x, y), path)
        samples.append((t, x, y, d, s))
    result["_samples"] = samples
    result["_path"] = path
    run = [s for s in samples if capture.t_run_start <= s[0] <= t_end]
    pos_u = position_uncertainty(cfg, plane, pre)
    finish_r = float(cfg.get("finish_radius_cm", 5.0))
    off_cm = float(cfg.get("off_path_cm", 3.0))
    end = path[-1]
    x0, y0 = _median_xy(pre[-5:])
    started = next((s[0] for s in run if math.hypot(s[1] - x0, s[2] - y0) > 1.0), None)
    arrived = next((s[0] for s in run if math.hypot(s[1] - end[0], s[2] - end[1]) <= finish_r), None)
    last = post[-5:] if len(post) >= 2 else run[-3:]
    xf, yf = _median_xy(last)
    off_time = 0.0
    for a, b in zip(run, run[1:]):
        if a[3] > off_cm:
            off_time += b[0] - a[0]
    devs = [s[3] for s in run]
    result["metrics"] = {
        "max_deviation_cm": _metric(max(devs), pos_u, "cm"),
        "mean_deviation_cm": _metric(float(np.mean(devs)), pos_u, "cm"),
        "completion_pct": _metric(100.0 * max(s[4] for s in run) / total, 100.0 * pos_u / total, "%"),
        "reached_end": _metric(arrived is not None, 0.0, "bool"),
        "lap_time_s": _metric(arrived - started, 2 * stats["median_interval_s"], "s") if (arrived and started) else None,
        "off_path_s": _metric(off_time, 2 * stats["median_interval_s"], "s"),
        "final_distance_to_end_cm": _metric(math.hypot(xf - end[0], yf - end[1]), pos_u, "cm"),
    }
    result["details"].update(
        {
            "path_length_cm": round(total, 2),
            "start_xy_cm": [round(x0, 2), round(y0, 2)],
            "final_xy_cm": [round(xf, 2), round(yf, 2)],
        }
    )
    for event in capture.device_log:
        s = nearest(samples, capture.t_run_start + event["t"] / 1000.0)
        result["intent_vs_observed"].append(
            {
                "t_s": round(event["t"] / 1000.0, 3),
                "firmware_event": event["e"],
                "firmware_value": event["v"],
                "camera_saw": {"deviation_cm": round(s[3], 1), "progress_pct": round(100.0 * s[4] / total, 1)},
            }
        )
    result["valid"] = True
    return result


def _path_images(measurement, record, verdict):
    images = measurement.get("_images") or {}
    plane = measurement.get("_plane")
    samples = measurement.get("_samples") or []
    out = {}
    if "last" in images and plane is not None and "_path" in measurement:
        text = draw.metric_text(measurement, [("max_deviation_cm", "max dev"), ("completion_pct", "done %")], verdict)
        driven = np.array([[s[1], s[2]] for s in samples]) if samples else np.zeros((0, 2))
        end = measurement["_path"][-1]
        out["overlay.png"] = draw.plane_overlay(
            images["last"], plane, verdict, text,
            paths=[(measurement["_path"], (220, 220, 220), 2), (driven, (255, 120, 200), 3)],
            points=[((float(end[0]), float(end[1])), (90, 220, 90), "finish")],
        )
    if samples:
        out["timeline.png"] = draw.series_chart(
            draw.metric_text(measurement, [("max_deviation_cm", "max deviation")], verdict), verdict,
            [s[0] for s in samples], {"distance from path": [s[3] for s in samples]}, "cm",
        )
    return out


def _path_observe(cfg, scene, plane, detections, images):
    pose, out = _observe_marker(cfg, plane, detections, "robot")
    if pose is None:
        return out
    d, s = project_on_path(pose[:2], np.asarray(cfg["path"], dtype=float))
    out["path"] = {"deviation_cm": round(d, 2), "progress_cm": round(s, 2)}
    return out


register(
    MeasureType(
        name="path_follow",
        summary="How closely a marker follows a reference path: max and mean deviation, % completed, lap time.",
        used_for="line followers, maze robots, guided carts",
        metrics=_path_metrics,
        measure=measure_path_follow,
        images=_path_images,
        samples=lambda m: _series_samples(m, ["t_s", "x_cm", "y_cm", "deviation_cm", "progress_cm"]),
        observe=_path_observe,
        summary_details=("start_xy_cm", "final_xy_cm", "path_length_cm"),
    )
)


# ---------------------------------------------------------------- tilt_balance

TILT_METRICS = {
    "max_tilt_deg": "deg",
    "mean_abs_tilt_deg": "deg",
    "tilt_rms_deg": "deg",
    "final_tilt_deg": "deg",
    "fell": "bool",
    "upright_s": "s",
    "drift_cm": "cm",
}


def _tilt_metrics(cfg):
    return dict(TILT_METRICS)


def measure_tilt_balance(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    result, detections, images, plane, stats = start_plane("tilt_balance", cfg, scene, capture, TILT_METRICS)
    if plane is None:
        return result
    raw = track_marker(detections, plane, int(cfg["marker_id"]))
    settle = float(cfg.get("settle_s", 0.4))
    pre, post = _rest(raw, capture, settle)
    if not _require_marker(result, pre, post, "robot", need_post=False):
        return result
    upright = math.radians(float(cfg.get("upright_deg", 90.0)))
    fall_deg = float(cfg.get("fall_deg", 45.0))
    samples = [(s[0], math.degrees(_wrap(s[3] - upright)), s[1]) for s in raw]
    result["_samples"] = samples
    t_end = capture.t_run_end + settle
    run = [s for s in samples if capture.t_run_start <= s[0] <= t_end]
    fell_at = next((s[0] for s in run if abs(s[1]) >= fall_deg), None)
    coverage = _coverage(detections, raw, capture.t_run_start, t_end)
    result["details"]["marker_coverage_during_motion"] = round(coverage, 3)
    if coverage < 0.5 and fell_at is None:
        result["problems"].append(f"The robot marker was only detected in {coverage:.0%} of frames during the run.")
        return result
    if not run:
        result["problems"].append("The robot marker was not visible during the run.")
        return result
    u = float(cfg.get("tilt_uncertainty_deg", 2.0))
    pos_u = position_uncertainty(cfg, plane, pre)
    tilts = np.array([s[1] for s in run])
    pre_s = [s for s in samples if s[0] < capture.t_run_start]
    post_s = [s for s in samples if s[0] > t_end]
    x0 = float(np.median([s[2] for s in pre_s[-5:]]))
    last = post_s if len(post_s) >= 2 else run[-3:]
    xf = float(np.median([s[2] for s in last]))
    final_tilt = float(np.median([s[1] for s in post_s])) if len(post_s) >= 2 else None
    upright_until = fell_at if fell_at is not None else capture.t_run_end
    result["metrics"] = {
        "max_tilt_deg": _metric(float(np.max(np.abs(tilts))), u, "deg"),
        "mean_abs_tilt_deg": _metric(float(np.mean(np.abs(tilts))), u, "deg"),
        "tilt_rms_deg": _metric(float(np.sqrt(np.mean(tilts ** 2))), u, "deg"),
        "final_tilt_deg": _metric(final_tilt, u, "deg") if final_tilt is not None else None,
        "fell": _metric(fell_at is not None, 0.0, "bool"),
        "upright_s": _metric(max(0.0, upright_until - capture.t_run_start), 2 * stats["median_interval_s"], "s"),
        "drift_cm": _metric(xf - x0, pos_u * math.sqrt(2), "cm"),
    }
    result["details"]["tilt_sign"] = "positive = leaning counter-clockwise (towards -x), negative = towards +x"
    if fell_at is not None:
        result["details"]["fell_at_s"] = round(fell_at - capture.t_run_start, 3)
    for event in capture.device_log:
        s = nearest(samples, capture.t_run_start + event["t"] / 1000.0)
        result["intent_vs_observed"].append(
            {"t_s": round(event["t"] / 1000.0, 3), "firmware_event": event["e"], "firmware_value": event["v"], "camera_saw": {"tilt_deg": round(s[1], 1)}}
        )
    result["_events"] = _event_ticks(capture)
    result["valid"] = True
    return result


def _tilt_images(measurement, record, verdict):
    samples = measurement.get("_samples") or []
    if not samples:
        return {}
    fall = None
    for req in (record.get("contract") or {}).get("requirements", []):
        if req.get("metric") == "max_tilt_deg" and "max" in req:
            fall = req["max"]
    guides = [("limit", fall), ("-limit", -fall)] if fall is not None else []
    title = draw.metric_text(measurement, [("max_tilt_deg", "max tilt"), ("upright_s", "upright s")], verdict)
    return {"timeline.png": draw.series_chart(title, verdict, [s[0] for s in samples], {"tilt": [s[1] for s in samples]}, "deg", guides=guides, events=measurement.get("_events"))}


def _tilt_observe(cfg, scene, plane, detections, images):
    pose, out = _observe_marker(cfg, plane, detections, "robot")
    if pose is not None:
        out["tilt_deg"] = round(math.degrees(_wrap(pose[2] - math.radians(float(cfg.get("upright_deg", 90.0))))), 2)
    return out


register(
    MeasureType(
        name="tilt_balance",
        summary="Tilt of a robot seen from the side: max and mean tilt, whether and when it fell, sideways drift.",
        used_for="self-balancing robots, walking robots, inverted pendulums",
        metrics=_tilt_metrics,
        measure=measure_tilt_balance,
        images=_tilt_images,
        samples=lambda m: _series_samples(m, ["t_s", "tilt_deg", "x_cm"]),
        observe=_tilt_observe,
        summary_details=("fell_at_s",),
    )
)


# ---------------------------------------------------------------- linear_position

LINEAR_METRICS = {
    "final_position_cm": "cm",
    "max_position_cm": "cm",
    "max_position_error_cm": "cm",
    "mean_position_error_cm": "cm",
    "repeatability_cm": "cm",
    "drift_cm": "cm",
    "off_axis_cm": "cm",
    "steps_seen": "count",
}


def _linear_metrics(cfg):
    return dict(LINEAR_METRICS)


def measure_linear_position(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    result, detections, images, plane, stats = start_plane("linear_position", cfg, scene, capture, LINEAR_METRICS)
    if plane is None:
        return result
    raw = track_marker(detections, plane, int(cfg["marker_id"]))
    settle = float(cfg.get("settle_s", 0.4))
    pre, post = _rest(raw, capture, settle)
    if not _require_marker(result, pre, post, "carriage"):
        return result
    axis = math.radians(float(cfg.get("axis_deg", 0.0)))
    along = np.array([math.cos(axis), math.sin(axis)])
    across = np.array([-math.sin(axis), math.cos(axis)])
    origin = np.array(cfg["origin"], dtype=float) if "origin" in cfg else np.array(_median_xy(pre[-5:]))
    samples = []
    for t, x, y, _ in raw:
        rel = np.array([x, y]) - origin
        samples.append((t, float(rel @ along), float(rel @ across)))
    result["_samples"] = samples
    pos_u = position_uncertainty(cfg, plane, pre)
    t_end = capture.t_run_end + settle
    run = [s for s in samples if capture.t_run_start <= s[0] <= t_end] or samples
    post_s = [s for s in samples if s[0] > t_end]
    final = float(np.median([s[1] for s in post_s]))
    scale = float(cfg.get("target_unit_cm", 0.1))
    event = cfg.get("target_event", "TARGET")
    steps = _step_errors(capture, samples, lambda s: s[1], event, scale, settle)
    errors = [s["error"] for s in steps if s["error"] is not None]
    step_metrics = _step_metrics(steps, pos_u, "cm", "position")
    result["metrics"] = {
        "final_position_cm": _metric(final, pos_u, "cm"),
        "max_position_cm": _metric(max(s[1] for s in run), pos_u, "cm"),
        **step_metrics,
        "drift_cm": _metric(errors[-1] - errors[0], pos_u * math.sqrt(2), "cm") if len(errors) >= 2 else None,
        "off_axis_cm": _metric(max(abs(s[2]) for s in run), pos_u, "cm"),
    }
    result["details"]["origin_cm"] = [round(float(origin[0]), 2), round(float(origin[1]), 2)]
    result["details"]["steps"] = [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items() if not k.startswith("_")} for s in steps]
    result["_steps"] = steps
    result["intent_vs_observed"] = _step_intents(steps, event, "cm")
    result["valid"] = True
    return result


def _linear_images(measurement, record, verdict):
    samples = measurement.get("_samples") or []
    if not samples:
        return {}
    steps = [(s["_window"][0], s["_window"][1], s["target"]) for s in measurement.get("_steps", [])]
    title = draw.metric_text(measurement, [("max_position_error_cm", "max err"), ("repeatability_cm", "repeat")], verdict)
    return {"timeline.png": draw.series_chart(title, verdict, [s[0] for s in samples], {"camera position": [s[1] for s in samples]}, "cm", steps=steps)}


def _linear_observe(cfg, scene, plane, detections, images):
    pose, out = _observe_marker(cfg, plane, detections, "carriage")
    return out


register(
    MeasureType(
        name="linear_position",
        summary="Position of a carriage along an axis: error at each commanded step, repeatability, drift (missed steps).",
        used_for="3D printers, CNC machines, camera sliders, pen plotters, linear actuators",
        metrics=_linear_metrics,
        measure=measure_linear_position,
        images=_linear_images,
        samples=lambda m: _series_samples(m, ["t_s", "position_cm", "off_axis_cm"]),
        observe=_linear_observe,
        summary_details=("steps", "origin_cm"),
    )
)


# ---------------------------------------------------------------- actuation

ACTUATION_METRICS = {
    "actuated": "bool",
    "travel_cm": "cm",
    "latency_s": "s",
    "hold_s": "s",
    "release_latency_s": "s",
    "returned": "bool",
    "final_offset_cm": "cm",
}


def _actuation_metrics(cfg):
    return dict(ACTUATION_METRICS)


def measure_actuation(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    result, detections, images, plane, stats = start_plane("actuation", cfg, scene, capture, ACTUATION_METRICS)
    if plane is None:
        return result
    raw = track_marker(detections, plane, int(cfg["marker_id"]))
    settle = float(cfg.get("settle_s", 0.4))
    pre, post = _rest(raw, capture, settle)
    if not _require_marker(result, pre, post, "moving part"):
        return result
    x0, y0 = _median_xy(pre[-5:])
    samples = [(s[0], math.hypot(s[1] - x0, s[2] - y0)) for s in raw]
    result["_samples"] = samples
    pos_u = position_uncertainty(cfg, plane, pre)
    threshold = float(cfg.get("threshold_cm", max(0.5, 2 * pos_u)))
    t_end = capture.t_run_end + settle
    run = [s for s in samples if capture.t_run_start <= s[0] <= t_end]
    coverage = _coverage(detections, raw, capture.t_run_start, t_end)
    if coverage < 0.5:
        result["warnings"].append(f"The moving part was only detected in {coverage:.0%} of frames during the run.")
    timing_u = float(cfg.get("timing_uncertainty_s", 0.05)) + stats["median_interval_s"]
    on_name, off_name = cfg.get("on_event", "ON"), cfg.get("off_event", "OFF")
    on_events = [e for e in capture.device_log if e["e"] == on_name]
    t_on = capture.t_run_start + (on_events[0]["t"] / 1000.0 if on_events else 0.0)
    moved_at = next((s[0] for s in run if s[0] >= t_on and s[1] > threshold), None)
    off_events = [e for e in capture.device_log if e["e"] == off_name and capture.t_run_start + e["t"] / 1000.0 >= t_on]
    t_off = capture.t_run_start + off_events[0]["t"] / 1000.0 if off_events else None
    released_at = None
    if t_off is not None and moved_at is not None:
        released_at = next((s[0] for s in samples if s[0] >= t_off and s[1] <= threshold), None)
    longest = current = 0.0
    for a, b in zip(run, run[1:]):
        if a[1] > threshold and b[1] > threshold:
            current += b[0] - a[0]
            longest = max(longest, current)
        else:
            current = 0.0
    travel = max([s[1] for s in run] or [0.0])
    final_offset = float(np.median([d for t, d in samples if t > t_end]))
    result["metrics"] = {
        "actuated": _metric(moved_at is not None, 0.0, "bool"),
        "travel_cm": _metric(travel, pos_u * math.sqrt(2), "cm"),
        "latency_s": _metric(moved_at - t_on, timing_u, "s") if moved_at is not None else None,
        "hold_s": _metric(longest, 2 * timing_u, "s"),
        "release_latency_s": _metric(released_at - t_off, timing_u, "s") if released_at is not None else None,
        "returned": _metric(final_offset <= threshold, 0.0, "bool"),
        "final_offset_cm": _metric(final_offset, pos_u * math.sqrt(2), "cm"),
    }
    result["details"]["threshold_cm"] = round(threshold, 3)
    result["details"]["rest_xy_cm"] = [round(x0, 2), round(y0, 2)]
    for event in capture.device_log:
        t_abs = capture.t_run_start + event["t"] / 1000.0
        now, later = nearest(samples, t_abs), nearest(samples, t_abs + 0.5)
        result["intent_vs_observed"].append(
            {
                "t_s": round(event["t"] / 1000.0, 3),
                "firmware_event": event["e"],
                "firmware_value": event["v"],
                "camera_saw": {"moved_cm": round(now[1], 2), "moved_cm_0_5s_later": round(later[1], 2)},
            }
        )
    result["_events"] = _event_ticks(capture)
    result["_threshold"] = threshold
    result["valid"] = True
    return result


def _actuation_images(measurement, record, verdict):
    samples = measurement.get("_samples") or []
    if not samples:
        return {}
    title = draw.metric_text(measurement, [("travel_cm", "travel"), ("latency_s", "latency")], verdict)
    return {"timeline.png": draw.series_chart(title, verdict, [s[0] for s in samples], {"moved from rest": [s[1] for s in samples]}, "cm", guides=[("threshold", measurement.get("_threshold", 0.5))], events=measurement.get("_events"))}


def _actuation_observe(cfg, scene, plane, detections, images):
    pose, out = _observe_marker(cfg, plane, detections, "moving part")
    return out


register(
    MeasureType(
        name="actuation",
        summary="Whether a part moved when commanded: travel, delay after the command, hold time, release and return.",
        used_for="solenoids, door locks, gates, relays with a visible armature, valves",
        metrics=_actuation_metrics,
        measure=measure_actuation,
        images=_actuation_images,
        samples=lambda m: _series_samples(m, ["t_s", "moved_cm"]),
        observe=_actuation_observe,
        summary_details=("threshold_cm", "rest_xy_cm"),
    )
)


# ---------------------------------------------------------------- zone_check

ZONE_METRICS = {
    "correct_count": "count",
    "wrong_count": "count",
    "missing_count": "count",
    "all_correct": "bool",
    "sort_time_s": "s",
}


def _zone_metrics(cfg):
    return dict(ZONE_METRICS)


def zone_of(x: float, y: float, zones: dict[str, Any]) -> str:
    for name, (x0, y0, x1, y1) in zones.items():
        if min(x0, x1) <= x <= max(x0, x1) and min(y0, y1) <= y <= max(y0, y1):
            return name
    return "none"


def measure_zone_check(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    result, detections, images, plane, stats = start_plane("zone_check", cfg, scene, capture, ZONE_METRICS)
    if plane is None:
        return result
    zones = {name: [float(v) for v in box] for name, box in cfg["zones"].items()}
    expected = {int(k): v for k, v in cfg["objects"].items()}
    settle = float(cfg.get("settle_s", 0.4))
    t_end = capture.t_run_end + settle
    objects = {}
    missing, correct, wrong = 0, 0, 0
    entered_times = []
    for mid, want in expected.items():
        track = track_marker(detections, plane, mid)
        pre, post = _rest(track, capture, settle)
        if not track:
            result["problems"].append(f"Object marker {mid} was never visible.")
            continue
        info: dict[str, Any] = {"expected_zone": want}
        if len(post) < 2:
            missing += 1
            info["final_zone"] = "not visible"
            result["warnings"].append(f"Object {mid} was not visible after the run (it may have left the work area).")
        else:
            fx, fy = _median_xy(post)
            final_zone = zone_of(fx, fy, zones)
            info.update(final_zone=final_zone, final_xy_cm=[round(fx, 2), round(fy, 2)])
            if final_zone == want:
                correct += 1
                outside = [s[0] for s in track if capture.t_run_start <= s[0] <= t_end and zone_of(s[1], s[2], zones) != want]
                entered_times.append((max(outside) if outside else capture.t_run_start) - capture.t_run_start)
            else:
                wrong += 1
        objects[mid] = info
        result.setdefault("_tracks", {})[mid] = track
    if result["problems"]:
        return result
    result["metrics"] = {
        "correct_count": _metric(correct, 0.0, "count"),
        "wrong_count": _metric(wrong, 0.0, "count"),
        "missing_count": _metric(missing, 0.0, "count"),
        "all_correct": _metric(correct == len(expected), 0.0, "bool"),
        "sort_time_s": _metric(max(entered_times), 2 * stats["median_interval_s"], "s") if correct == len(expected) and entered_times else None,
    }
    result["details"]["objects"] = {str(k): v for k, v in objects.items()}
    result["_samples"] = [(s[0], mid, s[1], s[2]) for mid, track in result.get("_tracks", {}).items() for s in track]
    result["_samples"].sort(key=lambda s: s[0])
    tracks = result.get("_tracks", {})
    log = capture.device_log
    for i, event in enumerate(log):
        mid = int(event["v"])
        if mid not in tracks:
            continue
        t_next = capture.t_run_start + log[i + 1]["t"] / 1000.0 if i + 1 < len(log) else t_end
        s = nearest(tracks[mid], t_next)
        seen = zone_of(s[1], s[2], zones) if s else "not visible"
        result["intent_vs_observed"].append(
            {"t_s": round(event["t"] / 1000.0, 3), "firmware_event": event["e"], "firmware_value": mid, "camera_saw": {"object": mid, "zone": seen}}
        )
    result["valid"] = True
    return result


def _zone_images(measurement, record, verdict):
    images = measurement.get("_images") or {}
    plane = measurement.get("_plane")
    if "last" not in images or plane is None:
        return {}
    objects = measurement.get("details", {}).get("objects", {})
    boxes = [(tuple(box), (0, 140, 255), name) for name, box in (measurement.get("_zones") or {}).items()]
    points = []
    for mid, info in objects.items():
        if "final_xy_cm" in info:
            ok = info["final_zone"] == info["expected_zone"]
            points.append((tuple(info["final_xy_cm"]), (90, 220, 90) if ok else (60, 60, 235), f"{mid} -> {info['final_zone']}"))
    text = draw.metric_text(measurement, [("correct_count", "correct"), ("wrong_count", "wrong")], verdict)
    return {"overlay.png": draw.plane_overlay(images["last"], plane, verdict, text, boxes=boxes, points=points)}


def _measure_zone_with_boxes(cfg, scene, capture):
    result = measure_zone_check(cfg, scene, capture)
    result["_zones"] = cfg["zones"]
    return result


def _zone_samples(measurement):
    samples = measurement.get("_samples") or []
    if not samples:
        return ["t_s", "object", "x_cm", "y_cm"], []
    t0 = samples[0][0]
    return ["t_s", "object", "x_cm", "y_cm"], [[f"{t - t0:.3f}", mid, f"{x:.2f}", f"{y:.2f}"] for t, mid, x, y in samples]


def _zone_observe(cfg, scene, plane, detections, images):
    out: dict[str, Any] = {"problems": [], "objects": {}}
    for key in cfg["objects"]:
        mid = int(key)
        poses = [marker_pose(d[mid], plane) for d in detections if mid in d]
        if not poses:
            out["problems"].append(f"Object marker {mid} is not visible.")
            continue
        x, y = float(np.median([p[0] for p in poses])), float(np.median([p[1] for p in poses]))
        out["objects"][str(mid)] = {"x_cm": round(x, 2), "y_cm": round(y, 2), "zone": zone_of(x, y, cfg["zones"])}
    return out


register(
    MeasureType(
        name="zone_check",
        summary="Which zone each marked object ends up in: correct, wrong and missing counts, time to sort.",
        used_for="sorters, conveyors, pick-and-place arms, ball launchers",
        metrics=_zone_metrics,
        measure=_measure_zone_with_boxes,
        images=_zone_images,
        samples=_zone_samples,
        observe=_zone_observe,
        summary_details=("objects",),
    )
)
