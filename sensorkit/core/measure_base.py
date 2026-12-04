"""Shared building blocks for measurement types, and the measurement registry.

A measurement type turns the camera frames of one run into metrics. Each one
registers a :class:`MeasureType` with:

* ``metrics(cfg)``   the metric names (and units) a contract may require;
* ``measure(cfg, scene, capture)`` the measurement itself;
* optional ``images`` (evidence pictures), ``samples`` (CSV rows) and
  ``observe`` (a no-motion reading for setting up the camera).

Every measurement returns the same structure::

    {
      "type": ..., "valid": bool, "problems": [...], "warnings": [...],
      "metrics": {name: {"value": v, "uncertainty": u, "unit": str} | None},
      "intent_vs_observed": [...],   # firmware log events next to what the camera saw
      "details": {...}
    }

``valid`` is False when the evidence cannot support a verdict. A metric that is
``None`` on a valid measurement means the behaviour was never observed. The
verdict code (``verdict.py``) only sees these metrics, so a new measurement type
never changes how PASS / FAIL / INCONCLUSIVE are decided.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import cv2
import numpy as np

from .camera import Detector, Plane, decode, fit_plane, marker_pose


@dataclass
class Capture:
    """Everything recorded during one physical run."""

    frames: list[tuple[float, bytes]]
    t_run_start: float  # monotonic seconds, when the device accepted /run
    t_run_end: float  # monotonic seconds, when the firmware reported it finished
    device_log: list[dict[str, Any]] = field(default_factory=list)
    run_args: dict[str, int] = field(default_factory=dict)


# ---------------------------------------------------------------- registry


@dataclass
class MeasureType:
    name: str
    summary: str
    used_for: str
    metrics: Callable[[dict[str, Any]], dict[str, str]]
    measure: Callable[[dict[str, Any], dict[str, Any], Capture], dict[str, Any]]
    # (measurement, record, verdict) -> {"overlay.png": image, "timeline.png": image}
    images: Callable[[dict[str, Any], dict[str, Any], str], dict[str, np.ndarray]] | None = None
    # measurement -> (header, rows) for samples.csv
    samples: Callable[[dict[str, Any]], tuple[list[str], list[list[Any]]]] | None = None
    # (cfg, scene, plane, detections, images) -> extra fields for `observe`
    observe: Callable[..., dict[str, Any]] | None = None
    # details keys copied into the short result Kiro reads
    summary_details: tuple[str, ...] = ()


_REGISTRY: dict[str, MeasureType] = {}


def register(measure_type: MeasureType) -> MeasureType:
    if measure_type.name in _REGISTRY:
        raise ValueError(f"Measurement type {measure_type.name!r} is already registered")
    _REGISTRY[measure_type.name] = measure_type
    return measure_type


def get_type(name: str | None) -> MeasureType:
    if name not in _REGISTRY:
        raise ValueError(f"Unknown measurement type {name!r}. Available: {sorted(_REGISTRY)}")
    return _REGISTRY[name]


def all_types() -> list[MeasureType]:
    return [_REGISTRY[k] for k in sorted(_REGISTRY)]


# ---------------------------------------------------------------- helpers


def _metric(value: Any, uncertainty: float, unit: str) -> dict[str, Any]:
    if isinstance(value, (float, np.floating)):
        value = round(float(value), 3)
    if isinstance(value, np.bool_):
        value = bool(value)
    if isinstance(value, np.integer):
        value = int(value)
    return {"value": value, "uncertainty": round(float(uncertainty), 3), "unit": unit}


def _wrap(angle: float) -> float:
    return (angle + math.pi) % (2 * math.pi) - math.pi


def _circular_median(angles: list[float]) -> float:
    mean = math.atan2(sum(math.sin(a) for a in angles), sum(math.cos(a) for a in angles))
    return mean + float(np.median([_wrap(a - mean) for a in angles]))


def _detect_frames(frames: list[tuple[float, bytes]], scene: dict[str, Any]):
    detector = Detector(scene.get("dictionary", "DICT_4X4_50"))
    detections = []
    images = {}
    for index, (t, jpeg) in enumerate(frames):
        image = decode(jpeg)
        if index == 0:
            images["first"] = image
        images["last"] = image
        detections.append((t, detector.detect(image), image if index == 0 else None))
    return detections, images


def _frame_stats(frames: list[tuple[float, bytes]]) -> dict[str, float]:
    times = np.array([t for t, _ in frames])
    intervals = np.diff(times) if len(times) > 1 else np.array([1.0])
    median = float(np.median(intervals))
    return {
        "frames": int(len(times)),
        # Frames can share a timestamp on a coarse clock; keep fps finite so it
        # stays reportable and JSON-serialisable.
        "fps": round(1.0 / median, 2) if median > 0 else 0.0,
        "median_interval_s": median,
        "max_gap_s": float(np.max(intervals)),
    }


def empty_result(type_name: str, metric_names, problems: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": type_name,
        "valid": False,
        "problems": list(problems or []),
        "warnings": [],
        "metrics": {name: None for name in metric_names},
        "intent_vs_observed": [],
        "details": {},
        "_images": {},
        "_samples": [],
    }


def start_plane(type_name: str, cfg: dict[str, Any], scene: dict[str, Any], capture: Capture, metric_names):
    """Detect markers in every frame and fit the reference plane.

    Returns (result, detections, images, plane, stats). ``plane`` is None when
    the reference markers cannot support a measurement; ``result`` then already
    explains why.
    """
    detections, images = _detect_frames(capture.frames, scene)
    stats = _frame_stats(capture.frames)
    result = empty_result(type_name, metric_names)
    result["_images"] = images
    result["details"]["frames"] = stats
    plane, plane_problems = fit_plane([d for _, d, _ in detections], scene)
    result["problems"] += plane_problems
    if plane is not None:
        result["_plane"] = plane
        result["details"]["reference_size_error_cm"] = round(plane.reference_size_error_cm, 3)
        result["details"]["camera_shift_px"] = round(plane.camera_shift_px, 2)
    return result, detections, images, plane, stats


def track_marker(detections, plane: Plane, marker_id: int) -> list[tuple[float, float, float, float]]:
    """(t, x_cm, y_cm, heading_rad) for every frame in which the marker was seen."""
    samples = []
    for t, markers, _ in detections:
        if marker_id in markers:
            x, y, th = marker_pose(markers[marker_id], plane)
            samples.append((t, x, y, th))
    return samples


def position_uncertainty(cfg: dict[str, Any], plane: Plane, rest_samples=None) -> float:
    """Base camera position uncertainty in cm, widened by reference-size error and jitter at rest."""
    u = float(cfg.get("position_uncertainty_cm", 1.0)) + min(plane.reference_size_error_cm / 2.0, 2.0)
    if rest_samples is not None and len(rest_samples) >= 2:
        pts = np.array([[s[1], s[2]] for s in rest_samples])
        u += 2 * float(np.max(np.std(pts, axis=0)))
    return u


def nearest(samples, t: float):
    return min(samples, key=lambda s: abs(s[0] - t)) if samples else None


def log_windows(capture: Capture, events: set[str] | None = None, settle_s: float = 0.0):
    """Split the run at firmware log events.

    Returns [(event, t_from_abs, t_to_abs)] where each window lasts until the
    next selected event, or until the end of the run plus ``settle_s``.
    """
    chosen = [e for e in capture.device_log if events is None or e["e"] in events]
    out = []
    for i, event in enumerate(chosen):
        start = capture.t_run_start + event["t"] / 1000.0
        end = (
            capture.t_run_start + chosen[i + 1]["t"] / 1000.0
            if i + 1 < len(chosen)
            else capture.t_run_end + settle_s
        )
        out.append((event, start, end))
    return out


def settled(samples, t_from: float, t_to: float, fraction: float = 0.3):
    """Samples from the last ``fraction`` of a window: where the hardware ended up for that step."""
    inside = [s for s in samples if t_from <= s[0] <= t_to]
    if not inside:
        return []
    cut = t_to - (t_to - t_from) * fraction
    tail = [s for s in inside if s[0] >= cut]
    return tail or inside[-1:]


def segment_states(
    times: list[float], states: list[Any], min_segment_s: float
) -> list[tuple[Any, float, float]]:
    """Run-length encode per-frame states into (state, t_start, t_end) segments.

    Each frame's state holds from the midpoint with the previous frame to the
    midpoint with the next. Segments shorter than ``min_segment_s`` are merged
    into the preceding segment (single-frame glitches).
    """
    if not times:
        return []
    bounds = [times[0]] + [(a + b) / 2 for a, b in zip(times, times[1:])] + [times[-1]]
    segments: list[list[Any]] = []
    for i, state in enumerate(states):
        if segments and segments[-1][0] == state:
            segments[-1][2] = bounds[i + 1]
        else:
            segments.append([state, bounds[i], bounds[i + 1]])
    cleaned: list[list[Any]] = []
    for seg in segments:
        if cleaned and (seg[2] - seg[1]) < min_segment_s:
            cleaned[-1][2] = seg[2]
            continue
        if cleaned and cleaned[-1][0] == seg[0]:
            cleaned[-1][2] = seg[2]
            continue
        cleaned.append(seg)
    return [(s, a, b) for s, a, b in cleaned]


def window_segments(segments, t_start: float, t_end: float):
    """Clip segments to [t_start, t_end] and make times relative to t_start."""
    out = []
    for state, a, b in segments:
        a2, b2 = max(a, t_start), min(b, t_end)
        if b2 - a2 > 1e-6:
            out.append((state, a2 - t_start, b2 - t_start))
    return out


def tokens_of(window, skip=("dark", "off", "", None)) -> list[Any]:
    """Distinct consecutive states seen, ignoring blank ones."""
    tokens: list[Any] = []
    for state, _, _ in window:
        if state in skip:
            continue
        if not tokens or tokens[-1] != state:
            tokens.append(state)
    return tokens


def state_intents(capture: Capture, window, names: set[str], normalise=lambda s: s.lower()):
    """For each firmware event naming a state, what the camera mostly saw until the next event."""
    ws, we = capture.t_run_start, capture.t_run_end
    events = [e for e in capture.device_log if normalise(e["e"]) in names or e["e"] in ("DONE", "STOPPED")]
    out = []
    for i, event in enumerate(events):
        if normalise(event["e"]) not in names:
            continue
        start = event["t"] / 1000.0
        end = events[i + 1]["t"] / 1000.0 if i + 1 < len(events) else (we - ws)
        overlap: dict[str, float] = {}
        for s, a, b in window:
            o = min(b, end) - max(a, start)
            if o > 0:
                overlap[str(s)] = overlap.get(str(s), 0.0) + o
        seen = max(overlap, key=overlap.get) if overlap else "nothing"
        out.append(
            {
                "from_s": round(start, 3),
                "to_s": round(end, 3),
                "firmware_event": event["e"],
                "camera_saw": seen,
                "matches": seen == normalise(event["e"]),
            }
        )
    return out


def rectify(image: np.ndarray, plane: Plane, box: tuple[float, float, float, float], px_per_cm: float) -> np.ndarray:
    """Warp a plane rectangle (x0, y0, x1, y1 in cm) into an upright image.

    Row 0 is the rectangle's top (largest y), so text and displays read normally
    when +y points to the top of the device, as in every SensorKit scene.
    """
    x0, y0, x1, y1 = box
    width = max(2, int(round((x1 - x0) * px_per_cm)))
    height = max(2, int(round((y1 - y0) * px_per_cm)))
    to_out = np.array([[px_per_cm, 0, -x0 * px_per_cm], [0, -px_per_cm, y1 * px_per_cm], [0, 0, 1]], dtype=np.float64)
    return cv2.warpPerspective(image, to_out @ plane.H, (width, height), flags=cv2.INTER_LINEAR)


def circle_mask(plane: Plane, center, radius_cm: float, shape: tuple[int, int]) -> np.ndarray:
    cx, cy = center
    angles = np.linspace(0, 2 * math.pi, 32, endpoint=False)
    circle = np.stack([cx + radius_cm * np.cos(angles), cy + radius_cm * np.sin(angles)], axis=1)
    poly = plane.to_image(circle).astype(np.int32)
    mask = np.zeros(shape, dtype=np.uint8)
    cv2.fillPoly(mask, [poly], 255)
    return mask


def adaptive_threshold(values, min_contrast: float, absolute: float) -> tuple[float, bool]:
    """Threshold halfway between dark and bright, or ``absolute`` if the value never changed."""
    arr = np.asarray(values, dtype=float)
    lo, hi = float(np.percentile(arr, 5)), float(np.percentile(arr, 95))
    if hi - lo >= min_contrast:
        return (lo + hi) / 2, True
    return absolute, False


def require_frame_rate(result: dict[str, Any], stats: dict[str, float], min_interval_s: float) -> bool:
    if stats["median_interval_s"] > min_interval_s:
        result["problems"].append(
            f"Camera frame rate is too low ({stats['fps']} fps) for this measurement. "
            "Move closer to the Wi-Fi router or lower the camera resolution."
        )
        return False
    return True


def require_coverage(result: dict[str, Any], capture: Capture) -> bool:
    times = [t for t, _ in capture.frames]
    if times[0] > capture.t_run_start + 0.2 or times[-1] < capture.t_run_end:
        result["problems"].append("The recording does not cover the whole run.")
        return False
    return True
