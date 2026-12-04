"""Evidence pictures: overlays on camera frames, timelines and charts.

Pure drawing code with no SensorKit state, so every measurement type can use it.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

import cv2
import numpy as np

LIGHT_COLORS = {"red": (60, 60, 235), "yellow": (40, 210, 245), "green": (90, 220, 90)}
NAMED_COLORS = {
    "red": (60, 60, 235),
    "orange": (40, 140, 250),
    "yellow": (40, 210, 245),
    "green": (90, 220, 90),
    "cyan": (220, 220, 60),
    "blue": (235, 120, 50),
    "purple": (210, 80, 170),
    "magenta": (200, 60, 230),
    "white": (235, 235, 235),
}
BG = (24, 14, 30)
TEXT = (230, 230, 230)
DIM = (150, 140, 160)
SERIES_COLORS = [(255, 120, 200), (90, 220, 245), (90, 220, 90), (235, 160, 60)]


def verdict_color(verdict: str) -> tuple[int, int, int]:
    return {"PASS": (90, 220, 90), "FAIL": (60, 60, 235)}.get(verdict, (40, 190, 245))


def _title(img: np.ndarray, text: str, verdict: str) -> None:
    cv2.putText(img, text, (12, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, verdict_color(verdict), 2, cv2.LINE_AA)


def banner(img: np.ndarray, text: str, verdict: str) -> np.ndarray:
    out = img.copy()
    cv2.rectangle(out, (0, 0), (out.shape[1], 44), (20, 12, 28), -1)
    cv2.putText(out, text, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, verdict_color(verdict), 2, cv2.LINE_AA)
    return out


# ---------------------------------------------------------------- planar motion


def planar_overlay(image: np.ndarray, measurement: dict[str, Any], record: dict[str, Any], verdict: str) -> np.ndarray:
    out = image.copy()
    plane = measurement["_plane"]
    samples = measurement.get("_samples") or []
    if len(samples) > 1:
        pts = plane.to_image(np.array([[s[1], s[2]] for s in samples])).astype(np.int32)
        cv2.polylines(out, [pts], False, (255, 120, 200), 3, cv2.LINE_AA)
    details = measurement.get("details", {})
    start = details.get("start_pose")
    contract = record.get("contract") or {}
    expected_distance = None
    for req in contract.get("requirements", []):
        if req.get("metric") == "distance_cm" and "expected" in req:
            expected_distance = req["expected"]
    if start and expected_distance is not None:
        th = math.radians(start["heading_deg"])
        sx, sy = start["x_cm"], start["y_cm"]
        tx, ty = sx + expected_distance * math.cos(th), sy + expected_distance * math.sin(th)
        line = plane.to_image(np.array([[sx, sy], [tx, ty]])).astype(np.int32)
        cv2.line(out, tuple(line[0]), tuple(line[1]), (200, 200, 200), 1, cv2.LINE_AA)
        cv2.drawMarker(out, tuple(line[1]), (90, 220, 90), cv2.MARKER_CROSS, 22, 2)
    end = details.get("end_pose")
    if end:
        p = plane.to_image(np.array([[end["x_cm"], end["y_cm"]]])).astype(np.int32)[0]
        cv2.circle(out, tuple(p), 9, verdict_color(verdict), 2, cv2.LINE_AA)
    m = measurement.get("metrics", {})
    text = f"{verdict}  "
    for key, label in (("distance_cm", "dist"), ("lateral_cm", "side"), ("heading_error_deg", "head")):
        if m.get(key):
            text += f"{label} {m[key]['value']:+.1f}  "
    return banner(out, text, verdict)


# ---------------------------------------------------------------- state timelines


def state_timeline(
    title: str,
    verdict: str,
    intents: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    color_of=None,
) -> np.ndarray:
    """Two rows: what the firmware said, and what the camera saw.

    ``intents`` items have from_s, to_s, firmware_event; ``segments`` items have
    from_s, to_s, state. A state may combine names with '+' (two lights on).
    """
    color_of = color_of or (lambda name: LIGHT_COLORS.get(name, NAMED_COLORS.get(name, (200, 200, 200))))
    total = max([s["to_s"] for s in segments] + [i["to_s"] for i in intents] + [1.0])
    width, height = 1000, 260
    img = np.full((height, width, 3), BG, np.uint8)
    x0, x1 = 150, width - 30

    def x(t: float) -> int:
        return int(x0 + (x1 - x0) * t / total)

    def draw_row(y: int, items: list[tuple[float, float, str]], label: str) -> None:
        cv2.putText(img, label, (12, y + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, TEXT, 1, cv2.LINE_AA)
        for a, b, state in items:
            state = str(state)
            names = [] if state in ("dark", "off", "", "nothing") else state.split("+")
            if not names:
                cv2.rectangle(img, (x(a), y), (x(b), y + 40), (60, 50, 60), -1)
                continue
            band = 40 // len(names)
            for k, name in enumerate(names):
                color = color_of(name)
                labelled = color is None
                color = color or (110, 90, 120)
                cv2.rectangle(img, (x(a), y + k * band), (x(b), y + (k + 1) * band), color, -1)
                if labelled and x(b) - x(a) > 24:
                    cv2.putText(img, name[:12], (x(a) + 4, y + k * band + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.5, TEXT, 1, cv2.LINE_AA)
            cv2.rectangle(img, (x(a), y), (x(b), y + 40), (20, 10, 20), 1)

    draw_row(60, [(i["from_s"], i["to_s"], str(i["firmware_event"]).lower()) for i in intents], "firmware says")
    draw_row(130, [(s["from_s"], s["to_s"], s["state"]) for s in segments], "camera saw")
    step = max(1, int(math.ceil(total / 20)))
    for t in range(0, int(total) + 1, step):
        cv2.line(img, (x(t), 185), (x(t), 192), (180, 180, 180), 1)
        cv2.putText(img, f"{t}s", (x(t) - 8, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (180, 180, 180), 1, cv2.LINE_AA)
    _title(img, title, verdict)
    return img


def light_timeline(measurement: dict[str, Any], record: dict[str, Any], verdict: str) -> np.ndarray:
    segments = measurement["details"].get("segments", [])
    intents = measurement.get("intent_vs_observed", [])
    title = f"{verdict}  {record.get('contract', {}).get('id', '')}"
    return state_timeline(title, verdict, intents, segments)


def labelled_states(_name: str):
    """Colour function for states that are not colours (digits, text): grey bars with labels."""
    return None


# ---------------------------------------------------------------- charts


def series_chart(
    title: str,
    verdict: str,
    times: list[float],
    series: dict[str, Iterable[float | None]],
    unit: str,
    guides: list[tuple[str, float]] | None = None,
    events: list[tuple[float, str]] | None = None,
    steps: list[tuple[float, float, float]] | None = None,
) -> np.ndarray:
    """Values over time. ``guides`` are horizontal lines (e.g. limits), ``events``
    firmware log ticks, ``steps`` (t_from, t_to, target) the firmware's targets."""
    width, height = 1000, 360
    img = np.full((height, width, 3), BG, np.uint8)
    left, right, top, bottom = 80, width - 30, 60, height - 50
    values = [v for vals in series.values() for v in vals if v is not None and math.isfinite(v)]
    values += [g for _, g in (guides or [])]
    values += [s[2] for s in (steps or [])]
    if not times or not values:
        _title(img, title + "  (no data)", verdict)
        return img
    t0, t1 = min(times), max(max(times), min(times) + 1e-6)
    lo, hi = min(values), max(values)
    pad = max((hi - lo) * 0.1, 1e-3)
    lo, hi = lo - pad, hi + pad

    def px(t: float) -> int:
        return int(left + (right - left) * (t - t0) / (t1 - t0))

    def py(v: float) -> int:
        return int(bottom - (bottom - top) * (v - lo) / (hi - lo))

    cv2.rectangle(img, (left, top), (right, bottom), (60, 50, 70), 1)
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        cv2.putText(img, f"{v:.1f}", (8, py(v) + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, DIM, 1, cv2.LINE_AA)
    cv2.putText(img, unit, (8, top - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.45, DIM, 1, cv2.LINE_AA)
    for label, g in guides or []:
        cv2.line(img, (left, py(g)), (right, py(g)), (90, 90, 120), 1, cv2.LINE_AA)
        cv2.putText(img, label, (right - 140, py(g) - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, DIM, 1, cv2.LINE_AA)
    for a, b, target in steps or []:
        cv2.line(img, (px(max(a, t0)), py(target)), (px(min(b, t1)), py(target)), (200, 200, 200), 2, cv2.LINE_AA)
    for t, label in events or []:
        if t0 <= t <= t1:
            cv2.line(img, (px(t), top), (px(t), bottom), (80, 70, 90), 1)
            cv2.putText(img, label[:10], (px(t) + 3, top + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, DIM, 1, cv2.LINE_AA)
    for k, (label, vals) in enumerate(series.items()):
        color = SERIES_COLORS[k % len(SERIES_COLORS)]
        pts = [(px(t), py(v)) for t, v in zip(times, vals) if v is not None and math.isfinite(v)]
        if len(pts) > 1:
            cv2.polylines(img, [np.array(pts, np.int32)], False, color, 2, cv2.LINE_AA)
        cv2.putText(img, label, (left + 10 + 170 * k, bottom + 36), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    span = t1 - t0
    step = max(1, int(math.ceil(span / 12)))
    for s in range(0, int(span) + 1, step):
        cv2.putText(img, f"{s}s", (px(t0 + s) - 8, bottom + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.4, DIM, 1, cv2.LINE_AA)
    _title(img, title, verdict)
    return img


def plane_overlay(
    image: np.ndarray,
    plane,
    verdict: str,
    text: str,
    paths: list[tuple[np.ndarray, tuple[int, int, int], int]] | None = None,
    boxes: list[tuple[tuple[float, float, float, float], tuple[int, int, int], str]] | None = None,
    points: list[tuple[tuple[float, float], tuple[int, int, int], str]] | None = None,
) -> np.ndarray:
    """Draw plane-coordinate paths, boxes and points (all in cm) onto a camera frame."""
    out = image.copy()
    for pts, color, thickness in paths or []:
        if len(pts) > 1:
            img_pts = plane.to_image(np.asarray(pts, dtype=np.float64)).astype(np.int32)
            cv2.polylines(out, [img_pts], False, color, thickness, cv2.LINE_AA)
    for (x0, y0, x1, y1), color, label in boxes or []:
        corners = plane.to_image(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float64)).astype(np.int32)
        cv2.polylines(out, [corners], True, color, 2, cv2.LINE_AA)
        if label:
            cv2.putText(out, label, tuple(corners[3]), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    for (x, y), color, label in points or []:
        p = plane.to_image(np.array([[x, y]], dtype=np.float64)).astype(np.int32)[0]
        cv2.circle(out, tuple(p), 8, color, 2, cv2.LINE_AA)
        if label:
            cv2.putText(out, label, (int(p[0]) + 10, int(p[1]) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    return banner(out, text, verdict)


def metric_text(measurement: dict[str, Any], keys: list[tuple[str, str]], verdict: str) -> str:
    m = measurement.get("metrics", {})
    text = f"{verdict}  "
    for key, label in keys:
        item = m.get(key)
        if item and item.get("value") is not None:
            value = item["value"]
            text += f"{label} {value:.1f}  " if isinstance(value, float) else f"{label} {value}  "
    return text
