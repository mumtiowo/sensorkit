"""Ready-to-use measures that read regions of the image, located through the reference markers.

* ``color_timing``     RGB LEDs, WS2812 strips: colour per region, colour order, time per colour
* ``liquid_level``     pumps, watering systems: level in a container over time, fill time, overflow
* ``segment_display``  7-segment displays and LED matrices: value or pattern shown over time
"""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

from .. import evidence_draw as draw
from ..camera import Plane, decode
from ..measure_base import (
    Capture,
    MeasureType,
    _metric,
    adaptive_threshold,
    circle_mask,
    nearest,
    rectify,
    register,
    require_coverage,
    require_frame_rate,
    segment_states,
    start_plane,
    state_intents,
    tokens_of,
    window_segments,
)

DEFAULT_PALETTE = {
    "red": 0,
    "orange": 30,
    "yellow": 60,
    "green": 120,
    "cyan": 180,
    "blue": 240,
    "purple": 275,
    "magenta": 310,
}


def _segments_json(window):
    return [{"state": str(s), "from_s": round(a, 3), "to_s": round(b, 3), "duration_s": round(b - a, 3)} for s, a, b in window]


def _step_durations(window, skip=("off", "", "dark")) -> list[float]:
    """How long each value stayed before the next value replaced it, timed from the run start.

    The last value is not a step: the display may hold it after counting.
    """
    shown = [(s, a, b) for s, a, b in window if s not in skip]
    return [b - a for s, a, b in shown[:-1]]


# ---------------------------------------------------------------- color_timing


def _color_regions(cfg) -> list[str]:
    return list(cfg["regions"])


def _color_metrics(cfg):
    expected = list(dict.fromkeys(cfg.get("expected_sequence", [])))
    metrics = {f"{c}_s": "s" for c in expected}
    metrics.update({"sequence_ok": "bool", "off_s": "s", "wrong_color_s": "s", "cycle_s": "s"})
    if cfg.get("expected_final"):
        metrics.update({"pixels_ok": "bool", "wrong_pixels": "count"})
    return metrics


def classify_color(bgr_pixels: np.ndarray, cfg: dict[str, Any], palette: dict[str, float]) -> str:
    """Name the colour of an LED from its pixels: 'off', 'white', a palette name or 'unknown'."""
    if bgr_pixels.size == 0:
        return "off"
    hsv = cv2.cvtColor(bgr_pixels.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(float)
    bright = hsv[hsv[:, 2] >= float(cfg.get("min_brightness", 120))]
    if len(bright) < float(cfg.get("min_lit_fraction", 0.25)) * len(hsv):
        return "off"
    if float(np.median(bright[:, 1])) < float(cfg.get("min_saturation", 70)):
        return "white"
    hues = np.radians(bright[:, 0] * 2.0)
    hue = math.degrees(math.atan2(float(np.mean(np.sin(hues))), float(np.mean(np.cos(hues))))) % 360
    best, best_err = "unknown", 360.0
    for name, h in palette.items():
        err = abs((hue - float(h) + 180) % 360 - 180)
        if err < best_err:
            best, best_err = name, err
    return best if best_err <= float(cfg.get("max_hue_error_deg", 25)) else "unknown"


def _region_pixels(image: np.ndarray, masks: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    return {name: image[mask > 0] for name, mask in masks.items()}


def _color_masks(plane: Plane, cfg, shape):
    return {name: circle_mask(plane, spec["center"], float(spec.get("radius_cm", 1.0)), shape) for name, spec in cfg["regions"].items()}


def measure_color_timing(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    metric_names = _color_metrics(cfg)
    result, detections, images, plane, stats = start_plane("color_timing", cfg, scene, capture, metric_names)
    if plane is None:
        return result
    min_segment = float(cfg.get("min_segment_s", 0.2))
    if not require_frame_rate(result, stats, min_segment) or not require_coverage(result, capture):
        return result
    palette = cfg.get("palette") or DEFAULT_PALETTE
    regions = _color_regions(cfg)
    main = cfg.get("sequence_region", regions[0])
    masks = _color_masks(plane, cfg, images["first"].shape[:2])
    times, per_region = [], {name: [] for name in regions}
    for t, jpeg in capture.frames:
        pixels = _region_pixels(decode(jpeg), masks)
        times.append(t)
        for name in regions:
            per_region[name].append(classify_color(pixels[name], cfg, palette))
    result["_samples"] = [(t, *[per_region[n][i] for n in regions]) for i, t in enumerate(times)]
    result["_regions"] = regions
    ws, we = capture.t_run_start, capture.t_run_end
    windows = {name: window_segments(segment_states(times, per_region[name], min_segment), ws, we) for name in regions}
    window = windows[main]
    timing_u = float(cfg.get("timing_uncertainty_s", 0.08)) + stats["median_interval_s"]
    expected = list(cfg.get("expected_sequence", []))
    if cfg.get("repeat_sequence_by_run_arg"):
        expected = expected * max(1, int(capture.run_args.get("a", 1)))
    metrics: dict[str, Any] = {}
    for color in dict.fromkeys(cfg.get("expected_sequence", [])):
        durations = [b - a for s, a, b in window if s == color]
        metrics[f"{color}_s"] = _metric(float(np.mean(durations)), timing_u, "s") if durations else None
    tokens = tokens_of(window)
    metrics["sequence_ok"] = _metric(tokens == expected, 0.0, "bool")
    metrics["off_s"] = _metric(sum(b - a for s, a, b in window if s == "off"), timing_u, "s")
    allowed = set(expected) | {"off"}
    metrics["wrong_color_s"] = _metric(sum(b - a for s, a, b in window if s not in allowed), timing_u, "s")
    lit = [(a, b) for s, a, b in window if s != "off"]
    metrics["cycle_s"] = _metric(lit[-1][1] - lit[0][0], 2 * timing_u, "s") if lit else None
    finals = {}
    if cfg.get("expected_final"):
        for name in regions:
            seen = [s for s, a, b in windows[name] if s != "off"]
            finals[name] = seen[-1] if seen else "off"
        wrong = [n for n, want in cfg["expected_final"].items() if finals.get(n) != want]
        metrics["pixels_ok"] = _metric(not wrong, 0.0, "bool")
        metrics["wrong_pixels"] = _metric(len(wrong), 0.0, "count")
        result["details"]["final_colors"] = finals
        result["details"]["wrong_pixels"] = wrong
    result["metrics"] = metrics
    result["details"].update(
        {
            "observed_sequence": tokens,
            "expected_sequence": expected,
            "segments": _segments_json(window),
            "sequence_region": main,
        }
    )
    names = set(palette) | {"white"}
    result["intent_vs_observed"] = state_intents(capture, window, names)
    result["valid"] = True
    return result


def _color_images(measurement, record, verdict):
    if not measurement.get("valid"):
        return {}
    title = f"{verdict}  {record.get('contract', {}).get('id', '')}"
    return {"timeline.png": draw.state_timeline(title, verdict, measurement.get("intent_vs_observed", []), measurement["details"].get("segments", []))}


def _color_samples(measurement):
    samples = measurement.get("_samples") or []
    regions = measurement.get("_regions") or []
    if not samples:
        return ["t_s"] + regions, []
    t0 = samples[0][0]
    return ["t_s"] + regions, [[f"{s[0] - t0:.3f}", *s[1:]] for s in samples]


def _color_observe(cfg, scene, plane, detections, images):
    masks = _color_masks(plane, cfg, images[-1].shape[:2])
    pixels = _region_pixels(images[-1], masks)
    palette = cfg.get("palette") or DEFAULT_PALETTE
    return {"colors": {name: classify_color(pixels[name], cfg, palette) for name in masks}}


register(
    MeasureType(
        name="color_timing",
        summary="Colour of each LED region over time: colour order, time per colour, wrong colours, final colour per pixel.",
        used_for="RGB LEDs, WS2812 / NeoPixel strips, status indicators",
        metrics=_color_metrics,
        measure=measure_color_timing,
        images=_color_images,
        samples=_color_samples,
        observe=_color_observe,
        summary_details=("observed_sequence", "expected_sequence", "final_colors", "wrong_pixels"),
    )
)


# ---------------------------------------------------------------- liquid_level

LEVEL_METRICS = {
    "start_level_cm": "cm",
    "final_level_cm": "cm",
    "max_level_cm": "cm",
    "rise_cm": "cm",
    "fill_time_s": "s",
    "fill_rate_cm_s": "cm/s",
    "overflow": "bool",
}


def _level_metrics(cfg):
    return dict(LEVEL_METRICS)


def _liquid_mask(column_img: np.ndarray, cfg: dict[str, Any], baseline: np.ndarray | None) -> np.ndarray:
    spec = cfg.get("liquid_hsv")
    if spec:
        hsv = cv2.cvtColor(column_img, cv2.COLOR_BGR2HSV)
        lo_h, hi_h = (int(v) // 2 for v in spec.get("h", [0, 360]))
        h = hsv[:, :, 0]
        in_hue = (h >= lo_h) & (h <= hi_h) if lo_h <= hi_h else (h >= lo_h) | (h <= hi_h)
        return in_hue & (hsv[:, :, 1] >= int(spec.get("s_min", 60))) & (hsv[:, :, 2] >= int(spec.get("v_min", 40)))
    diff = np.abs(column_img.astype(np.int16) - baseline.astype(np.int16)).max(axis=2)
    return diff >= int(cfg.get("min_diff", 40))


def level_from_mask(mask: np.ndarray, px_per_cm: float, min_fill: float = 0.5) -> float:
    """Liquid height in cm: the highest row (counted from the bottom) where the column is mostly
    liquid and most rows below it are liquid too, so foam or a stray reflection does not count."""
    rows = mask.mean(axis=1)[::-1] >= min_fill  # bottom row first
    if not rows.any():
        return 0.0
    filled = np.cumsum(rows)
    best = 0
    for i in range(len(rows)):
        if rows[i] and filled[i] >= 0.6 * (i + 1):
            best = i + 1
    return best / px_per_cm


def _levels(cfg, plane, frames) -> list[tuple[float, float]]:
    box = [float(v) for v in cfg["column"]]
    ppc = float(cfg.get("px_per_cm", 10))
    baseline = None
    out = []
    for t, jpeg in frames:
        column = rectify(decode(jpeg), plane, box, ppc)
        if baseline is None:
            baseline = column
        out.append((t, level_from_mask(_liquid_mask(column, cfg, baseline), ppc)))
    return out


def measure_liquid_level(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    result, detections, images, plane, stats = start_plane("liquid_level", cfg, scene, capture, LEVEL_METRICS)
    if plane is None:
        return result
    if not require_coverage(result, capture):
        return result
    samples = _levels(cfg, plane, capture.frames)
    result["_samples"] = samples
    settle = float(cfg.get("settle_s", 0.5))
    pre = [v for t, v in samples if t < capture.t_run_start]
    post = [v for t, v in samples if t > capture.t_run_end + settle]
    if len(pre) < 2 or len(post) < 2:
        result["problems"].append("The container needs to be visible before and after the run (lengthen pre_roll_s / post_roll_s).")
        return result
    x0, y0, x1, y1 = (float(v) for v in cfg["column"])
    height = y1 - y0
    ppc = float(cfg.get("px_per_cm", 10))
    u = float(cfg.get("level_uncertainty_cm", 0.3)) + 1.0 / ppc + min(plane.reference_size_error_cm / 2.0, 1.0)
    start, final = float(np.median(pre)), float(np.median(post))
    run = [(t, v) for t, v in samples if t >= capture.t_run_start]
    max_level = max(v for _, v in run)
    rise = final - start
    fill_time = None
    if rise > 2 * u:
        target = start + 0.95 * rise
        reached = next((t for t, v in run if v >= target), None)
        if reached is not None:
            fill_time = reached - capture.t_run_start
    overflow_at = float(cfg.get("overflow_cm", height - 0.5))
    timing_u = 2 * stats["median_interval_s"]
    result["metrics"] = {
        "start_level_cm": _metric(start, u, "cm"),
        "final_level_cm": _metric(final, u, "cm"),
        "max_level_cm": _metric(max_level, u, "cm"),
        "rise_cm": _metric(rise, u * math.sqrt(2), "cm"),
        "fill_time_s": _metric(fill_time, timing_u, "s") if fill_time is not None else None,
        "fill_rate_cm_s": _metric(rise / fill_time, (u * math.sqrt(2)) / fill_time, "cm/s") if fill_time else None,
        "overflow": _metric(max_level >= overflow_at, 0.0, "bool"),
    }
    result["details"].update({"column_height_cm": round(height, 2), "overflow_level_cm": round(overflow_at, 2), "method": "colour" if cfg.get("liquid_hsv") else "change from first frame"})
    for event in capture.device_log:
        s = nearest(samples, capture.t_run_start + event["t"] / 1000.0)
        result["intent_vs_observed"].append(
            {"t_s": round(event["t"] / 1000.0, 3), "firmware_event": event["e"], "firmware_value": event["v"], "camera_saw": {"level_cm": round(s[1], 2)}}
        )
    result["_events"] = [(capture.t_run_start + e["t"] / 1000.0, e["e"]) for e in capture.device_log]
    result["_overflow"] = overflow_at
    result["valid"] = True
    return result


def _level_images(measurement, record, verdict):
    samples = measurement.get("_samples") or []
    if not samples:
        return {}
    title = draw.metric_text(measurement, [("final_level_cm", "final"), ("fill_time_s", "fill s")], verdict)
    return {"timeline.png": draw.series_chart(title, verdict, [s[0] for s in samples], {"liquid level": [s[1] for s in samples]}, "cm", guides=[("overflow", measurement.get("_overflow", 0.0))], events=measurement.get("_events"))}


def _level_samples(measurement):
    samples = measurement.get("_samples") or []
    if not samples:
        return ["t_s", "level_cm"], []
    t0 = samples[0][0]
    return ["t_s", "level_cm"], [[f"{t - t0:.3f}", f"{v:.2f}"] for t, v in samples]


def _level_observe(cfg, scene, plane, detections, images):
    if not cfg.get("liquid_hsv"):
        return {"note": "This scene measures change from the first frame, so a still image has no level. Run a test to measure."}
    ppc = float(cfg.get("px_per_cm", 10))
    column = rectify(images[-1], plane, [float(v) for v in cfg["column"]], ppc)
    return {"level_cm": round(level_from_mask(_liquid_mask(column, cfg, None), ppc), 2)}


register(
    MeasureType(
        name="liquid_level",
        summary="Liquid height in a marked container over time: start, final and max level, fill time, overflow.",
        used_for="pumps, plant watering, drink dispensers, tank controllers",
        metrics=_level_metrics,
        measure=measure_liquid_level,
        images=_level_images,
        samples=_level_samples,
        observe=_level_observe,
        summary_details=("column_height_cm", "overflow_level_cm", "method"),
    )
)


# ---------------------------------------------------------------- segment_display

SEGMENT_DIGITS = {
    "abcdef": "0", "bc": "1", "abdeg": "2", "abcdg": "3", "bcfg": "4", "acdfg": "5",
    "acdefg": "6", "cdefg": "6", "abc": "7", "abcf": "7", "abcdefg": "8", "abcdfg": "9",
    "abcfg": "9", "g": "-", "": " ",
}
SEGMENTS = "abcdefg"


def segment_points(digit: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Plane positions (cm) of the seven segments of one digit, +y up."""
    cx, cy = (float(v) for v in digit["center"])
    w, h = float(digit["width_cm"]), float(digit["height_cm"])
    slant = math.tan(math.radians(float(digit.get("slant_deg", 0.0))))
    raw = {
        "a": (0.0, h / 2), "b": (w / 2, h / 4), "c": (w / 2, -h / 4), "d": (0.0, -h / 2),
        "e": (-w / 2, -h / 4), "f": (-w / 2, h / 4), "g": (0.0, 0.0),
    }
    return {k: (cx + x + y * slant, cy + y) for k, (x, y) in raw.items()}


def _grid_points(cfg) -> list[tuple[float, float]]:
    x0, y0, x1, y1 = (float(v) for v in cfg["box"])
    rows, cols = int(cfg["rows"]), int(cfg["cols"])
    pts = []
    for r in range(rows):  # row 0 is the top
        for c in range(cols):
            pts.append((x0 + (c + 0.5) * (x1 - x0) / cols, y1 - (r + 0.5) * (y1 - y0) / rows))
    return pts


def _sample_points(cfg) -> list[tuple[float, float]]:
    if cfg.get("layout", "7seg") == "grid":
        return _grid_points(cfg)
    return [p for digit in cfg["digits"] for p in segment_points(digit).values()]


def _sample_radius(cfg) -> float:
    if "sample_radius_cm" in cfg:
        return float(cfg["sample_radius_cm"])
    if cfg.get("layout", "7seg") == "grid":
        x0, y0, x1, y1 = (float(v) for v in cfg["box"])
        return 0.25 * min(abs(x1 - x0) / int(cfg["cols"]), abs(y1 - y0) / int(cfg["rows"]))
    return 0.1 * min(float(d["width_cm"]) for d in cfg["digits"])


def _point_brightness(image: np.ndarray, masks: list[np.ndarray]) -> list[float]:
    value = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[:, :, 2]
    return [float(cv2.mean(value, mask=m)[0]) for m in masks]


def decode_display(lit: list[bool], cfg: dict[str, Any]) -> str:
    """Turn lit sample points into the shown value: digits for 7seg, a pattern name for grid."""
    if cfg.get("layout", "7seg") == "grid":
        cols = int(cfg["cols"])
        rows = ["".join("1" if lit[r * cols + c] else "0" for c in range(cols)) for r in range(int(cfg["rows"]))]
        if not any("1" in r for r in rows):
            return ""
        for name, pattern in (cfg.get("patterns") or {}).items():
            if list(pattern) == rows:
                return name
        return "?"
    chars = []
    for i in range(len(cfg["digits"])):
        on = "".join(SEGMENTS[k] for k in range(7) if lit[i * 7 + k])
        chars.append(SEGMENT_DIGITS.get(on, "?"))
    return "".join(chars).strip()


def _segment_metrics(cfg):
    metrics = {"unreadable_s": "s", "values_seen": "count", "mean_step_s": "s", "min_step_s": "s", "max_step_s": "s", "blank_s": "s"}
    if cfg.get("layout", "7seg") != "grid":
        metrics["final_number"] = "number"
    if "expected_sequence" in cfg:
        metrics["sequence_ok"] = "bool"
    if "expected_final" in cfg:
        metrics["final_ok"] = "bool"
    return metrics


def _segment_masks(plane, cfg, shape):
    r = _sample_radius(cfg)
    return [circle_mask(plane, p, r, shape) for p in _sample_points(cfg)]


def measure_segment_display(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    metric_names = _segment_metrics(cfg)
    result, detections, images, plane, stats = start_plane("segment_display", cfg, scene, capture, metric_names)
    if plane is None:
        return result
    min_segment = float(cfg.get("min_segment_s", 0.2))
    if not require_frame_rate(result, stats, min_segment) or not require_coverage(result, capture):
        return result
    masks = _segment_masks(plane, cfg, images["first"].shape[:2])
    times, brightness = [], []
    for t, jpeg in capture.frames:
        times.append(t)
        brightness.append(_point_brightness(decode(jpeg), masks))
    threshold, adaptive = adaptive_threshold(np.array(brightness).ravel(), float(cfg.get("min_contrast", 40)), float(cfg.get("lit_threshold", 150)))
    if not adaptive:
        result["warnings"].append(f"The display never changed brightness; judged against the absolute threshold {threshold:.0f}.")
    values = [decode_display([b > threshold for b in row], cfg) for row in brightness]
    result["_samples"] = list(zip(times, values))
    window = window_segments(segment_states(times, values, min_segment), capture.t_run_start, capture.t_run_end + float(cfg.get("settle_s", 0.3)))
    timing_u = float(cfg.get("timing_uncertainty_s", 0.08)) + stats["median_interval_s"]
    tokens = tokens_of(window, skip=("",))
    readable = [v for v in tokens if "?" not in v]
    steps = _step_durations(window, skip=("",))
    metrics: dict[str, Any] = {
        "unreadable_s": _metric(sum(b - a for s, a, b in window if "?" in s), timing_u, "s"),
        "values_seen": _metric(len(tokens), 0.0, "count"),
        "mean_step_s": _metric(float(np.mean(steps)), timing_u, "s") if steps else None,
        "min_step_s": _metric(min(steps), timing_u, "s") if steps else None,
        "max_step_s": _metric(max(steps), timing_u, "s") if steps else None,
        "blank_s": _metric(sum(b - a for s, a, b in window if s == ""), timing_u, "s"),
    }
    final = readable[-1] if readable else None
    if "final_number" in metric_names:
        try:
            metrics["final_number"] = _metric(float(final), 0.0, "number") if final not in (None, "-") else None
        except ValueError:
            metrics["final_number"] = None
    if "sequence_ok" in metric_names:
        metrics["sequence_ok"] = _metric(tokens == [str(v) for v in cfg["expected_sequence"]], 0.0, "bool")
    if "final_ok" in metric_names:
        metrics["final_ok"] = _metric(final == str(cfg["expected_final"]), 0.0, "bool")
    result["metrics"] = metrics
    result["details"].update(
        {"observed_sequence": tokens, "final_value": final, "segments": _segments_json(window), "brightness_threshold": round(threshold, 1)}
    )
    if "expected_sequence" in cfg:
        result["details"]["expected_sequence"] = [str(v) for v in cfg["expected_sequence"]]
    result["intent_vs_observed"] = _display_intents(capture, window, cfg)
    result["valid"] = True
    return result


def _display_intents(capture: Capture, window, cfg):
    """7seg: firmware logs SHOW <value>. Grid: firmware logs the pattern name as the event."""
    if cfg.get("layout", "7seg") == "grid":
        return state_intents(capture, window, {str(n).lower() for n in (cfg.get("patterns") or {})}, normalise=lambda s: s.lower())
    show = cfg.get("show_event", "SHOW")
    events = [e for e in capture.device_log if e["e"] in (show, "DONE", "STOPPED")]
    out = []
    end_all = capture.t_run_end - capture.t_run_start
    for i, event in enumerate(events):
        if event["e"] != show:
            continue
        start = event["t"] / 1000.0
        end = events[i + 1]["t"] / 1000.0 if i + 1 < len(events) else end_all
        overlap: dict[str, float] = {}
        for s, a, b in window:
            o = min(b, end) - max(a, start)
            if o > 0:
                overlap[s] = overlap.get(s, 0.0) + o
        seen = max(overlap, key=overlap.get) if overlap else "nothing"
        out.append({"from_s": round(start, 3), "to_s": round(end, 3), "firmware_event": f"{show} {event['v']}", "firmware_value": event["v"], "camera_saw": seen, "matches": seen == str(event["v"])})
    return out


def _segment_images(measurement, record, verdict):
    if not measurement.get("valid"):
        return {}
    title = f"{verdict}  {record.get('contract', {}).get('id', '')}"
    intents = [{**i, "firmware_event": str(i.get("firmware_value", i["firmware_event"])) if str(i["firmware_event"]).startswith("SHOW") else i["firmware_event"]} for i in measurement.get("intent_vs_observed", [])]
    segments = [{**s, "state": s["state"] or "off"} for s in measurement["details"].get("segments", [])]
    return {"timeline.png": draw.state_timeline(title, verdict, intents, segments, color_of=draw.labelled_states)}


def _value_samples(measurement):
    samples = measurement.get("_samples") or []
    if not samples:
        return ["t_s", "shown"], []
    t0 = samples[0][0]
    return ["t_s", "shown"], [[f"{t - t0:.3f}", v] for t, v in samples]


def _segment_observe(cfg, scene, plane, detections, images):
    masks = _segment_masks(plane, cfg, images[-1].shape[:2])
    values = _point_brightness(images[-1], masks)
    threshold = float(cfg.get("lit_threshold", 150))
    return {"display": decode_display([v > threshold for v in values], cfg), "note": f"Read with the absolute threshold {threshold:.0f}; tests adapt it to the recording."}


register(
    MeasureType(
        name="segment_display",
        summary="What a 7-segment display or LED matrix shows over time: values in order, final value, time per value.",
        used_for="7-segment counters and clocks, scoreboards, LED matrices",
        metrics=_segment_metrics,
        measure=measure_segment_display,
        images=_segment_images,
        samples=_value_samples,
        observe=_segment_observe,
        summary_details=("observed_sequence", "expected_sequence", "final_value"),
    )
)
