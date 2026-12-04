"""Turn recorded camera frames into physical measurements.

``measure(cfg, scene, capture)`` looks up the measurement type named in
``cfg["type"]`` in the registry (``measure_base``) and runs it. This module
defines the two original types, ``planar_motion`` and ``light_timing``; the
ready-to-use catalogue in ``sensorkit/core/measures/`` registers the rest.

Each measurement type returns the same structure::

    {
      "type": ..., "valid": bool, "problems": [...], "warnings": [...],
      "metrics": {name: {"value": v, "uncertainty": u, "unit": str} | None},
      "intent_vs_observed": [...],   # firmware log events next to what the camera saw
      "details": {...}
    }

``valid`` is False when the evidence cannot support a verdict (marker lost,
camera moved, lights not distinguishable). A metric that is ``None`` on a
valid measurement means the behaviour was never observed.
"""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

from . import evidence_draw as draw
from .camera import Plane, decode, fit_plane, marker_pose
from .measure_base import (  # noqa: F401 - re-exported for apps, tests and older imports
    Capture,
    MeasureType,
    _circular_median,
    _detect_frames,
    _frame_stats,
    _metric,
    _wrap,
    all_types,
    empty_result,
    get_type,
    register,
    segment_states,
)

PLANAR_METRICS = {
    "distance_cm": "cm",
    "lateral_cm": "cm",
    "heading_error_deg": "deg",
    "path_length_cm": "cm",
    "max_abs_lateral_cm": "cm",
    "final_x_cm": "cm",
    "final_y_cm": "cm",
    "travel_time_s": "s",
}
LIGHT_COMMON_METRICS = {"overlap_s": "s", "dark_s": "s", "cycle_s": "s", "sequence_ok": "bool"}


def known_metrics(cfg: dict[str, Any]) -> dict[str, str]:
    return get_type(cfg.get("type")).metrics(cfg)


def measure(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    measure_type = get_type(cfg.get("type"))
    if len(capture.frames) < 4:
        result = empty_result(cfg.get("type"), measure_type.metrics(cfg), [f"Only {len(capture.frames)} camera frames were recorded"])
        result.pop("_samples")
        return result
    return measure_type.measure(cfg, scene, capture)


# ---------------------------------------------------------------- planar motion


def _planar_metrics(cfg: dict[str, Any]) -> dict[str, str]:
    return dict(PLANAR_METRICS)


def measure_planar_motion(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    detections, images = _detect_frames(capture.frames, scene)
    stats = _frame_stats(capture.frames)
    problems: list[str] = []
    warnings: list[str] = []
    plane, plane_problems = fit_plane([d for _, d, _ in detections], scene)
    problems += plane_problems
    result: dict[str, Any] = {
        "type": "planar_motion",
        "valid": False,
        "problems": problems,
        "warnings": warnings,
        "metrics": {name: None for name in PLANAR_METRICS},
        "intent_vs_observed": [],
        "details": {"frames": stats},
        "_images": images,
        "_samples": [],
    }
    if plane is None:
        return result

    marker_id = int(cfg["marker_id"])
    samples = []
    for t, markers, _ in detections:
        if marker_id in markers:
            x, y, th = marker_pose(markers[marker_id], plane)
            samples.append((t, x, y, th))
    result["_samples"] = samples
    result["_plane"] = plane

    settle = float(cfg.get("settle_s", 0.4))
    pre = [s for s in samples if s[0] < capture.t_run_start]
    post = [s for s in samples if s[0] > capture.t_run_end + settle]
    moving_frames = [d for d in detections if capture.t_run_start <= d[0] <= capture.t_run_end + settle]
    moving_seen = [s for s in samples if capture.t_run_start <= s[0] <= capture.t_run_end + settle]
    coverage = len(moving_seen) / len(moving_frames) if moving_frames else 0.0
    result["details"]["marker_coverage_during_motion"] = round(coverage, 3)
    result["details"]["reference_size_error_cm"] = round(plane.reference_size_error_cm, 3)
    result["details"]["camera_shift_px"] = round(plane.camera_shift_px, 2)

    if len(pre) < 2:
        problems.append("The car marker was not visible before the run started.")
    if len(post) < 2:
        problems.append("The car marker was not visible after the car stopped (it may have left the camera view).")
    if coverage < 0.5:
        warnings.append(f"The car marker was only detected in {coverage:.0%} of frames while moving.")
    if problems:
        return result

    pre_tail = pre[-5:]
    x0, y0 = float(np.median([s[1] for s in pre_tail])), float(np.median([s[2] for s in pre_tail]))
    th0 = _circular_median([s[3] for s in pre_tail])
    x1, y1 = float(np.median([s[1] for s in post])), float(np.median([s[2] for s in post]))
    th1 = _circular_median([s[3] for s in post])

    fwd = np.array([math.cos(th0), math.sin(th0)])
    left = np.array([-math.sin(th0), math.cos(th0)])
    disp = np.array([x1 - x0, y1 - y0])
    distance = float(disp @ fwd)
    lateral = float(disp @ left)
    heading_error = math.degrees(_wrap(th1 - th0))

    motion = [s for s in samples if s[0] >= capture.t_run_start - 0.1]
    pts = np.array([[s[1], s[2]] for s in motion])
    path_length = float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1))) if len(pts) > 1 else 0.0
    rel = pts - np.array([x0, y0])
    max_abs_lateral = float(np.max(np.abs(rel @ left))) if len(rel) else 0.0

    start_motion = next((s[0] for s in motion if math.hypot(s[1] - x0, s[2] - y0) > 1.0), None)
    stop_motion = next(
        (s[0] for s in motion if start_motion and s[0] > start_motion and math.hypot(s[1] - x1, s[2] - y1) < 0.5),
        None,
    )
    travel_time = (stop_motion - start_motion) if (start_motion and stop_motion) else None

    post_pos_std = float(np.max(np.std(np.array([[s[1], s[2]] for s in post]), axis=0)))
    post_head_std = float(np.degrees(np.std([_wrap(s[3] - th1) for s in post])))
    pos_u = float(cfg.get("position_uncertainty_cm", 1.0)) + min(plane.reference_size_error_cm / 2.0, 2.0) + 2 * post_pos_std
    head_u = float(cfg.get("heading_uncertainty_deg", 2.0)) + 2 * post_head_std
    pair_u = pos_u * math.sqrt(2)

    result["metrics"] = {
        "distance_cm": _metric(distance, pair_u, "cm"),
        "lateral_cm": _metric(lateral, pair_u, "cm"),
        "heading_error_deg": _metric(heading_error, head_u * math.sqrt(2), "deg"),
        "path_length_cm": _metric(path_length, 2 * pos_u, "cm"),
        "max_abs_lateral_cm": _metric(max_abs_lateral, pair_u, "cm"),
        "final_x_cm": _metric(x1, pos_u, "cm"),
        "final_y_cm": _metric(y1, pos_u, "cm"),
        "travel_time_s": _metric(travel_time, 2 * stats["median_interval_s"], "s") if travel_time else None,
    }
    result["details"].update(
        {
            "start_pose": {"x_cm": round(x0, 2), "y_cm": round(y0, 2), "heading_deg": round(math.degrees(th0), 2)},
            "end_pose": {"x_cm": round(x1, 2), "y_cm": round(y1, 2), "heading_deg": round(math.degrees(th1), 2)},
            "lateral_sign": "positive = drifted to the car's left, negative = drifted to its right",
            "heading_sign": "positive = turned left (counter-clockwise), negative = turned right",
        }
    )

    for event in capture.device_log:
        t_abs = capture.t_run_start + event["t"] / 1000.0
        nearest = min(samples, key=lambda s: abs(s[0] - t_abs))
        d = np.array([nearest[1] - x0, nearest[2] - y0])
        result["intent_vs_observed"].append(
            {
                "t_s": round(event["t"] / 1000.0, 3),
                "firmware_event": event["e"],
                "firmware_value": event["v"],
                "camera_saw": {
                    "distance_cm": round(float(d @ fwd), 1),
                    "lateral_cm": round(float(d @ left), 1),
                    "heading_deg": round(math.degrees(_wrap(nearest[3] - th0)), 1),
                },
            }
        )
    result["valid"] = True
    return result


def _planar_images(measurement: dict[str, Any], record: dict[str, Any], verdict: str) -> dict[str, np.ndarray]:
    images = measurement.get("_images") or {}
    if "last" in images and measurement.get("_plane") is not None:
        return {"overlay.png": draw.planar_overlay(images["last"], measurement, record, verdict)}
    return {}


def _planar_samples(measurement: dict[str, Any]):
    samples = measurement.get("_samples") or []
    t0 = samples[0][0]
    rows = [[f"{t - t0:.3f}", f"{x:.2f}", f"{y:.2f}", f"{math.degrees(th):.2f}"] for t, x, y, th in samples]
    return ["t_s", "x_cm", "y_cm", "heading_deg"], rows


def _planar_observe(cfg, scene, plane, detections, images) -> dict[str, Any]:
    out: dict[str, Any] = {"problems": []}
    mid = int(cfg["marker_id"])
    poses = [marker_pose(d[mid], plane) for d in detections if mid in d]
    if not poses:
        out["problems"].append(f"Object marker {mid} not visible.")
        return out
    out["object_pose"] = {
        "x_cm": round(float(np.median([p[0] for p in poses])), 2),
        "y_cm": round(float(np.median([p[1] for p in poses])), 2),
        "heading_deg": round(math.degrees(float(np.median([p[2] for p in poses]))), 2),
        "spread_cm": round(float(np.ptp([p[0] for p in poses]) + np.ptp([p[1] for p in poses])), 3),
    }
    return out


register(
    MeasureType(
        name="planar_motion",
        summary="Position, sideways drift and heading of a marker that moves on a flat surface.",
        used_for="robot cars, carts, anything that drives from A to B",
        metrics=_planar_metrics,
        measure=measure_planar_motion,
        images=_planar_images,
        samples=_planar_samples,
        observe=_planar_observe,
        summary_details=("start_pose", "end_pose"),
    )
)


# ---------------------------------------------------------------- light timing


def _light_metrics(cfg: dict[str, Any]) -> dict[str, str]:
    metrics = {f"{name}_s": "s" for name in cfg.get("lights", {})}
    metrics.update(LIGHT_COMMON_METRICS)
    return metrics


def _light_masks(plane: Plane, lights: dict[str, Any], shape: tuple[int, int]) -> dict[str, np.ndarray]:
    masks = {}
    angles = np.linspace(0, 2 * math.pi, 32, endpoint=False)
    for name, spec in lights.items():
        cx, cy = spec["center"]
        r = float(spec["radius_cm"])
        circle = np.stack([cx + r * np.cos(angles), cy + r * np.sin(angles)], axis=1)
        poly = plane.to_image(circle).astype(np.int32)
        mask = np.zeros(shape, dtype=np.uint8)
        cv2.fillPoly(mask, [poly], 255)
        masks[name] = mask
    return masks


def _state_name(state: frozenset[str], order: list[str]) -> str:
    if not state:
        return "dark"
    return "+".join(name for name in order if name in state)


def measure_light_timing(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    lights: dict[str, Any] = cfg["lights"]
    order = list(lights)
    detections, images = _detect_frames(capture.frames, scene)
    stats = _frame_stats(capture.frames)
    problems: list[str] = []
    warnings: list[str] = []
    plane, plane_problems = fit_plane([d for _, d, _ in detections], scene)
    problems += plane_problems
    metric_names = known_metrics(cfg)
    result: dict[str, Any] = {
        "type": "light_timing",
        "valid": False,
        "problems": problems,
        "warnings": warnings,
        "metrics": {name: None for name in metric_names},
        "intent_vs_observed": [],
        "details": {"frames": stats},
        "_images": images,
        "_samples": [],
    }
    if plane is None:
        return result
    min_segment = float(cfg.get("min_segment_s", 0.2))
    if stats["median_interval_s"] > min_segment:
        problems.append(
            f"Camera frame rate is too low ({stats['fps']} fps) to time lights to {min_segment}s. Move closer to the Wi-Fi router or lower the resolution."
        )
        return result

    shape = images["first"].shape[:2]
    masks = _light_masks(plane, lights, shape)
    times: list[float] = []
    brightness: dict[str, list[float]] = {name: [] for name in order}
    for (t, jpeg), _ in zip(capture.frames, detections):
        value = cv2.cvtColor(decode(jpeg), cv2.COLOR_BGR2HSV)[:, :, 2]
        times.append(t)
        for name in order:
            brightness[name].append(float(cv2.mean(value, mask=masks[name])[0]))

    min_contrast = float(cfg.get("min_contrast", 25))
    absolute = float(cfg.get("lit_threshold", 150))
    lit: dict[str, list[bool]] = {}
    thresholds = {}
    for name in order:
        values = np.array(brightness[name])
        lo, hi = float(np.percentile(values, 5)), float(np.percentile(values, 95))
        if hi - lo >= min_contrast:
            threshold = (lo + hi) / 2
        else:
            threshold = absolute
            warnings.append(f"The {name} light never changed brightness; judged against the absolute threshold {absolute:.0f}.")
        thresholds[name] = {"low": round(lo, 1), "high": round(hi, 1), "threshold": round(threshold, 1)}
        lit[name] = [v > threshold for v in values]
    result["details"]["brightness"] = thresholds

    states = [frozenset(name for name in order if lit[name][i]) for i in range(len(times))]
    result["_samples"] = [(t, _state_name(s, order)) for t, s in zip(times, states)]
    segments = segment_states(times, states, min_segment)

    ws, we = capture.t_run_start, capture.t_run_end
    if times[0] > ws + 0.2 or times[-1] < we:
        problems.append("The recording does not cover the whole run.")
        return result
    window = []
    for state, a, b in segments:
        a2, b2 = max(a, ws), min(b, we)
        if b2 - a2 > 1e-6:
            window.append((state, a2 - ws, b2 - ws))
    timing_u = float(cfg.get("timing_uncertainty_s", 0.1)) + stats["median_interval_s"]

    metrics: dict[str, Any] = {}
    for name in order:
        durations = [b - a for s, a, b in window if s == frozenset([name])]
        metrics[f"{name}_s"] = _metric(float(np.mean(durations)), timing_u, "s") if durations else None
    metrics["overlap_s"] = _metric(sum(b - a for s, a, b in window if len(s) >= 2), timing_u, "s")
    metrics["dark_s"] = _metric(sum(b - a for s, a, b in window if not s), timing_u, "s")
    cycles = max(1, int(capture.run_args.get("a", 1)))
    expected_tokens = list(cfg.get("expected_sequence", order)) * cycles
    tokens: list[str] = []
    for s, a, b in window:
        if not s:
            continue
        name = _state_name(s, order)
        if not tokens or tokens[-1] != name:
            tokens.append(name)
    metrics["sequence_ok"] = _metric(tokens == expected_tokens, 0.0, "bool")
    exclusive = [(a, b) for s, a, b in window if len(s) == 1]
    metrics["cycle_s"] = _metric(exclusive[-1][1] - exclusive[0][0], 2 * timing_u, "s") if exclusive else None
    result["metrics"] = metrics
    result["details"]["observed_sequence"] = tokens
    result["details"]["expected_sequence"] = expected_tokens
    result["details"]["segments"] = [
        {"state": _state_name(s, order), "from_s": round(a, 3), "to_s": round(b, 3), "duration_s": round(b - a, 3)}
        for s, a, b in window
    ]

    # Firmware intent: phase events from the device log, compared with what was seen.
    phase_events = [e for e in capture.device_log if e["e"].lower() in lights or e["e"] in ("DONE", "STOPPED")]
    for i, event in enumerate(phase_events):
        if event["e"].lower() not in lights:
            continue
        start = event["t"] / 1000.0
        end = phase_events[i + 1]["t"] / 1000.0 if i + 1 < len(phase_events) else (we - ws)
        overlap: dict[str, float] = {}
        for s, a, b in window:
            o = min(b, end) - max(a, start)
            if o > 0:
                key = _state_name(s, order)
                overlap[key] = overlap.get(key, 0.0) + o
        seen = max(overlap, key=overlap.get) if overlap else "nothing"
        result["intent_vs_observed"].append(
            {
                "from_s": round(start, 3),
                "to_s": round(end, 3),
                "firmware_event": event["e"],
                "camera_saw": seen,
                "matches": seen == event["e"].lower(),
            }
        )
    result["valid"] = True
    return result


def _light_images(measurement: dict[str, Any], record: dict[str, Any], verdict: str) -> dict[str, np.ndarray]:
    if measurement.get("valid"):
        return {"timeline.png": draw.light_timeline(measurement, record, verdict)}
    return {}


def _light_samples(measurement: dict[str, Any]):
    samples = measurement.get("_samples") or []
    t0 = samples[0][0]
    return ["t_s", "lit"], [[f"{t - t0:.3f}", state] for t, state in samples]


def _light_observe(cfg, scene, plane, detections, images) -> dict[str, Any]:
    masks = _light_masks(plane, cfg["lights"], images[0].shape[:2])
    value = cv2.cvtColor(images[-1], cv2.COLOR_BGR2HSV)[:, :, 2]
    return {
        "light_brightness": {name: round(float(cv2.mean(value, mask=mask)[0]), 1) for name, mask in masks.items()},
        "note": f"Lights above {cfg.get('lit_threshold', 150)} count as lit when a light never changes during a run.",
    }


register(
    MeasureType(
        name="light_timing",
        summary="How long each light is on, overlaps, dark time and the order the lights came on.",
        used_for="traffic lights, status LEDs, signal lamps",
        metrics=_light_metrics,
        measure=measure_light_timing,
        images=_light_images,
        samples=_light_samples,
        observe=_light_observe,
        summary_details=("observed_sequence", "expected_sequence"),
    )
)


# The ready-to-use catalogue registers itself on import.
from . import measures  # noqa: E402,F401
