"""The ready-to-use measurement catalogue, on rendered frames with known ground truth.

These are synthetic camera recordings, not real hardware: real ArUco markers
and shapes drawn in perspective, with sensor noise and JPEG compression, run
through the same detection code as a phone camera.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sensorkit.core import measurement, verdict
from sensorkit.core.contract import ContractError, validate_requirements
from sensorkit.core.measure_base import get_type
from sensorkit.core.measures.markers import project_on_path
from sensorkit.core.measures.regions import DEFAULT_PALETTE, classify_color, decode_display, level_from_mask
from sensorkit.sim.render import SEVEN_SEGMENT_CHARS
from synthetic import SCENE, record


def run(cfg, capture):
    m = measurement.measure(cfg, SCENE, capture)
    assert m["valid"], m["problems"]
    return m


def value(m, name):
    item = m["metrics"][name]
    assert item is not None, f"{name} was not measured"
    return item["value"]


def check_artifacts(m, cfg):
    """Every measure must produce its evidence pictures and samples without errors."""
    mt = get_type(cfg["type"])
    rec = {"contract": {"id": "test", "requirements": []}}
    images = mt.images(m, rec, "PASS") if mt.images else {}
    for name, img in images.items():
        assert name.endswith(".png") and isinstance(img, np.ndarray) and img.ndim == 3
    header, rows = mt.samples(m)
    assert header and rows and all(len(r) == len(header) for r in rows)
    assert set(m["metrics"]) == set(mt.metrics(cfg))


def ramp(a, b, t, t0, duration):
    k = min(max((t - t0) / duration, 0.0), 1.0) if duration > 0 else 1.0
    return a + (b - a) * k


# ---------------------------------------------------------------- joint_angle

JOINT = {"type": "joint_angle", "marker_id": 4, "marker_size_cm": 5, "pivot": [30, 12], "settle_s": 0.3}


def servo_capture(gain=1.0):
    targets = [(0.0, 45), (1.0, 90), (2.0, 135)]

    def angle_at(t):
        angle = 0.0
        for t_cmd, target in targets:
            if t >= t_cmd:
                angle = ramp(angle, target * gain, t, t_cmd, abs(target * gain - angle) / 300.0)
        return angle

    def draw_at(t):
        return lambda r, img: r.arm(img, (30, 12), math.radians(angle_at(t)), 18, 4, 5)

    log = [{"t": int(t * 1000), "e": "TARGET", "v": v} for t, v in targets]
    return record(draw_at, 3.0, log=log)


def test_joint_angle_good_servo():
    m = run(JOINT, servo_capture())
    assert abs(value(m, "final_angle_deg") - 135) < 1.5
    assert abs(value(m, "sweep_deg") - 135) < 2.0
    assert value(m, "max_step_error_deg") < 1.5
    assert value(m, "steps_seen") == 3
    assert [round(i["firmware_value"]) for i in m["intent_vs_observed"]] == [45, 90, 135]
    check_artifacts(m, JOINT)


def test_joint_angle_short_servo_fails_the_contract():
    m = run(JOINT, servo_capture(gain=0.8))
    assert abs(value(m, "max_step_error_deg") - 27) < 2.0
    decision = verdict.evaluate([{"metric": "max_step_error_deg", "max": 3}], m)
    assert decision["verdict"] == "FAIL"


# ---------------------------------------------------------------- path_follow

PATH = {"type": "path_follow", "marker_id": 4, "path": [[10, 20], [50, 20]], "finish_radius_cm": 3}


def test_path_follow_measures_deviation():
    def pose(t):
        k = min(max(t / 4.0, 0.0), 1.0)
        return 10 + 40 * k, 20 + 3 * math.sin(math.pi * k)

    def draw_at(t):
        x, y = pose(t)
        return lambda r, img: r.draw_marker(img, 4, x, y, 0.0, 5)

    m = run(PATH, record(draw_at, 4.0, log=[{"t": 0, "e": "GO", "v": 0}]))
    assert abs(value(m, "max_deviation_cm") - 3) < 0.6
    assert value(m, "reached_end") is True
    assert value(m, "completion_pct") > 95
    assert value(m, "lap_time_s") is not None
    check_artifacts(m, PATH)


# ---------------------------------------------------------------- tilt_balance

TILT = {"type": "tilt_balance", "marker_id": 4, "marker_size_cm": 5, "fall_deg": 45}


def test_tilt_balance_detects_a_fall():
    def tilt(t):
        if t < 2.0:
            return 10 * math.sin(2 * math.pi * max(t, 0.0))
        return min(70.0, (t - 2.0) / 0.5 * 70.0)

    def draw_at(t):
        return lambda r, img: r.draw_marker(img, 4, 30, 20, math.radians(90 + tilt(t)), 5)

    m = run(TILT, record(draw_at, 3.0))
    assert value(m, "fell") is True
    assert abs(value(m, "upright_s") - 2.32) < 0.15
    assert abs(value(m, "max_tilt_deg") - 70) < 2.5
    assert abs(value(m, "final_tilt_deg") - 70) < 2.5
    assert abs(value(m, "drift_cm")) < 0.5
    check_artifacts(m, TILT)


# ---------------------------------------------------------------- linear_position

LINEAR = {"type": "linear_position", "marker_id": 4, "marker_size_cm": 5}


def carriage_capture(lost_per_step_cm=0.0):
    targets = [(0.0, 100), (1.0, 200), (2.0, 100), (3.0, 200)]  # mm

    def pos(t):
        p = 0.0
        for k, (t_cmd, target) in enumerate(targets):
            if t >= t_cmd:
                goal = target / 10.0 - lost_per_step_cm * k
                p = ramp(p, goal, t, t_cmd, abs(goal - p) / 20.0)
        return p

    def draw_at(t):
        return lambda r, img: r.draw_marker(img, 4, 10 + pos(t), 20, math.pi / 2, 5)

    log = [{"t": int(t * 1000), "e": "TARGET", "v": v} for t, v in targets]
    return record(draw_at, 4.0, log=log)


def test_linear_position_accurate_carriage():
    m = run(LINEAR, carriage_capture())
    assert value(m, "max_position_error_cm") < 0.5
    assert value(m, "repeatability_cm") < 0.5
    assert abs(value(m, "final_position_cm") - 20) < 0.5
    check_artifacts(m, LINEAR)


def test_linear_position_missed_steps_show_as_drift():
    m = run(LINEAR, carriage_capture(lost_per_step_cm=1.0))
    assert abs(value(m, "drift_cm") - (-3)) < 0.5
    assert abs(value(m, "repeatability_cm") - 2) < 0.5


# ---------------------------------------------------------------- actuation

ACTUATION = {"type": "actuation", "marker_id": 4, "marker_size_cm": 5}


def test_actuation_latency_travel_and_return():
    def offset(t):
        if t < 0.7:
            return 0.0
        if t < 2.15:
            return ramp(0, 4, t, 0.7, 0.1)
        return ramp(4, 0, t, 2.15, 0.1)

    def draw_at(t):
        return lambda r, img: r.draw_marker(img, 4, 30 + offset(t), 20, math.pi / 2, 5)

    log = [{"t": 500, "e": "ON", "v": 1}, {"t": 2000, "e": "OFF", "v": 0}]
    m = run(ACTUATION, record(draw_at, 3.0, log=log))
    assert value(m, "actuated") is True
    assert abs(value(m, "travel_cm") - 4) < 0.5
    assert 0.15 < value(m, "latency_s") < 0.4
    assert 0.1 < value(m, "release_latency_s") < 0.4
    assert value(m, "returned") is True
    check_artifacts(m, ACTUATION)


# ---------------------------------------------------------------- zone_check

ZONES = {"type": "zone_check", "zones": {"A": [5, 5, 25, 35], "B": [35, 5, 55, 35]}, "objects": {"4": "A", "5": "B"}}


def sorter_capture(second_goes_to):
    def draw_at(t):
        x4 = ramp(30, 15, t, 0.0, 1.0)
        x5 = ramp(30, second_goes_to, t, 1.0, 1.0)

        def draw(r, img):
            r.draw_marker(img, 4, x4, 15, math.pi / 2, 5)
            r.draw_marker(img, 5, x5, 28, math.pi / 2, 5)

        return draw

    log = [{"t": 0, "e": "SORT", "v": 4}, {"t": 1000, "e": "SORT", "v": 5}]
    return record(draw_at, 2.5, log=log)


def test_zone_check_all_correct():
    m = run(ZONES, sorter_capture(second_goes_to=45))
    assert value(m, "all_correct") is True
    assert value(m, "correct_count") == 2
    # Object 5 crosses into zone B (x >= 35) a third of the way through its 1 s move.
    assert 1.2 < value(m, "sort_time_s") < 1.5
    check_artifacts(m, ZONES)


def test_zone_check_wrong_bin_fails():
    m = run(ZONES, sorter_capture(second_goes_to=15))
    assert value(m, "wrong_count") == 1 and value(m, "all_correct") is False
    assert m["intent_vs_observed"][1]["camera_saw"]["zone"] == "A"
    assert verdict.evaluate([{"metric": "all_correct", "equals": True}], m)["verdict"] == "FAIL"


# ---------------------------------------------------------------- color_timing

COLOR = {"type": "color_timing", "regions": {"led": {"center": [30, 20], "radius_cm": 2.0}}, "expected_sequence": ["red", "green", "blue"]}
BGR = {"red": (40, 40, 255), "green": (60, 255, 60), "blue": (255, 80, 40), "off": (35, 30, 40)}


def rgb_capture(order):
    def color_at(t):
        if 0 <= t < 3:
            return order[int(t)]
        return "off"

    def draw_at(t):
        return lambda r, img: r.led(img, (30, 20), 3.0, BGR[color_at(t)])

    log = [{"t": 0, "e": "RED", "v": 0}, {"t": 1000, "e": "GREEN", "v": 1}, {"t": 2000, "e": "BLUE", "v": 2}, {"t": 3000, "e": "DONE", "v": 0}]
    return record(draw_at, 3.0, log=log)


def test_color_timing_sequence_and_durations():
    m = run(COLOR, rgb_capture(["red", "green", "blue"]))
    assert value(m, "sequence_ok") is True
    for c in ("red", "green", "blue"):
        assert abs(value(m, f"{c}_s") - 1.0) < 0.15
    assert all(i["matches"] for i in m["intent_vs_observed"])
    check_artifacts(m, COLOR)


def test_color_timing_swapped_channels():
    m = run(COLOR, rgb_capture(["green", "red", "blue"]))
    assert value(m, "sequence_ok") is False
    assert [i["camera_saw"] for i in m["intent_vs_observed"]] == ["green", "red", "blue"]


# ---------------------------------------------------------------- liquid_level

LEVEL = {"type": "liquid_level", "column": [25, 5, 35, 35], "liquid_hsv": {"h": [190, 230], "s_min": 60, "v_min": 40}}


def test_liquid_level_rise_and_fill_time():
    def level(t):
        return ramp(5, 20, t, 0.0, 3.0)

    def draw_at(t):
        def draw(r, img):
            r.poly(img, [(25, 5), (35, 5), (35, 35), (25, 35)], (200, 200, 200))
            r.poly(img, [(25, 5), (35, 5), (35, 5 + level(t)), (25, 5 + level(t))], (200, 120, 40))

        return draw

    m = run(LEVEL, record(draw_at, 3.0, log=[{"t": 0, "e": "PUMP_ON", "v": 1}, {"t": 3000, "e": "PUMP_OFF", "v": 0}]))
    assert abs(value(m, "start_level_cm") - 5) < 0.6
    assert abs(value(m, "final_level_cm") - 20) < 0.6
    assert abs(value(m, "fill_time_s") - 2.85) < 0.25
    assert value(m, "overflow") is False
    check_artifacts(m, LEVEL)


# ---------------------------------------------------------------- segment_display

DIGIT = {"center": [30, 20], "width_cm": 10, "height_cm": 18}
SEGMENT = {"type": "segment_display", "digits": [DIGIT], "expected_sequence": ["0", "1", "2", "3"], "expected_final": "3"}


def test_segment_display_counter():
    def shown(t):
        return str(min(3, max(0, int(t / 0.8)))) if t >= 0 else " "

    def draw_at(t):
        return lambda r, img: r.seven_segment(img, DIGIT, SEVEN_SEGMENT_CHARS[shown(t)])

    log = [{"t": int(k * 800), "e": "SHOW", "v": k} for k in range(4)]
    m = run(SEGMENT, record(draw_at, 3.2, log=log))
    assert value(m, "sequence_ok") is True
    assert value(m, "final_number") == 3
    assert abs(value(m, "mean_step_s") - 0.8) < 0.12
    assert all(i["matches"] for i in m["intent_vs_observed"])
    check_artifacts(m, SEGMENT)


def test_grid_patterns_decode():
    cfg = {"layout": "grid", "rows": 2, "cols": 3, "patterns": {"smile": ["101", "010"]}}
    assert decode_display([True, False, True, False, True, False], cfg) == "smile"
    assert decode_display([True] * 6, cfg) == "?"
    assert decode_display([False] * 6, cfg) == ""


# ---------------------------------------------------------------- display_text (OCR)


def _ocr_available() -> bool:
    from sensorkit.core.measures.ocr import OcrUnavailable, tesseract

    try:
        tesseract()
        return True
    except OcrUnavailable:
        return False


TEXT = {"type": "display_text", "region": [10, 12, 50, 28], "px_per_cm": 12, "expected_sequence": ["HELLO", "READY"], "expected_final": "READY"}


@pytest.mark.skipif(not _ocr_available(), reason="Tesseract OCR is not installed")
def test_display_text_reads_the_screen():
    def text(t):
        return "HELLO" if t < 1.5 else "READY"

    def draw_at(t):
        return lambda r, img: r.screen_text(img, (10, 12, 50, 28), text(t))

    m = run(TEXT, record(draw_at, 3.0, log=[{"t": 0, "e": "BOOT", "v": 0}]))
    assert m["details"]["observed_texts"] == ["HELLO", "READY"], m["details"]
    assert value(m, "final_text_ok") is True
    assert value(m, "sequence_ok") is True
    check_artifacts(m, TEXT)


def test_missing_tesseract_is_inconclusive(monkeypatch):
    from sensorkit.core.measures import ocr

    def unavailable():
        raise ocr.OcrUnavailable("Tesseract OCR is not installed")

    monkeypatch.setattr(ocr, "tesseract", unavailable)
    cap = record(lambda t: (lambda r, img: r.screen_text(img, (10, 12, 50, 28), "HI")), 1.0)
    m = measurement.measure(TEXT, SCENE, cap)
    assert not m["valid"] and "not installed" in m["problems"][0]
    assert verdict.evaluate([{"metric": "final_text_ok", "equals": True}], m)["verdict"] == "INCONCLUSIVE"


# ---------------------------------------------------------------- registry and contracts

ALL_CFGS = [JOINT, PATH, TILT, LINEAR, ACTUATION, ZONES, COLOR, LEVEL, SEGMENT, TEXT]


def test_every_catalogue_type_is_registered():
    names = {t.name for t in measurement.all_types()}
    assert {c["type"] for c in ALL_CFGS} | {"planar_motion", "light_timing"} == names


@pytest.mark.parametrize("cfg", ALL_CFGS, ids=lambda c: c["type"])
def test_contracts_accept_only_the_types_metrics(cfg):
    metrics = measurement.known_metrics(cfg)
    name = next(iter(metrics))
    validate_requirements(cfg, [{"metric": name, "min": 0}])
    with pytest.raises(ContractError):
        validate_requirements(cfg, [{"metric": "not_a_metric", "min": 0}])


def test_lost_reference_markers_are_inconclusive():
    cap = record(lambda t: (lambda r, img: img.__setitem__(slice(None), 0)), 1.0)
    for cfg in ALL_CFGS:
        m = measurement.measure(cfg, SCENE, cap)
        assert not m["valid"] and any("Reference marker" in p for p in m["problems"]), cfg["type"]


# ---------------------------------------------------------------- properties

points = st.tuples(st.floats(-50, 50, allow_nan=False), st.floats(-50, 50, allow_nan=False))


@settings(max_examples=150, deadline=None)
@given(st.lists(points, min_size=2, max_size=6), points, st.floats(0, 1))
def test_path_projection_properties(path_pts, point, k):
    path = np.array(path_pts, dtype=float)
    lengths = np.linalg.norm(np.diff(path, axis=0), axis=1)
    total = float(np.sum(lengths))
    d, s = project_on_path(point, path)
    assert d >= 0 and -1e-9 <= s <= total + 1e-9
    if total > 1e-3:
        # A point taken on the path itself is at distance 0 from it.
        target = k * total
        i = int(np.searchsorted(np.cumsum(lengths), target, side="left"))
        i = min(i, len(lengths) - 1)
        before = float(np.sum(lengths[:i]))
        frac = 0.0 if lengths[i] < 1e-12 else (target - before) / lengths[i]
        on_path = path[i] + frac * (path[i + 1] - path[i])
        assert project_on_path(on_path, path)[0] < 1e-6


@settings(max_examples=100, deadline=None)
@given(st.integers(0, 60), st.integers(1, 20))
def test_liquid_level_counts_filled_rows(filled_rows, px_per_cm):
    mask = np.zeros((60, 8), dtype=bool)
    if filled_rows:
        mask[-filled_rows:, :] = True  # liquid fills from the bottom
    assert level_from_mask(mask, px_per_cm) == pytest.approx(filled_rows / px_per_cm)


@settings(max_examples=150)
@given(st.text(alphabet="0123456789", min_size=1, max_size=4))
def test_seven_segment_decode_round_trip(shown):
    cfg = {"digits": [{}] * len(shown)}
    lit = [seg in SEVEN_SEGMENT_CHARS[ch] for ch in shown for seg in "abcdefg"]
    assert decode_display(lit, cfg) == shown


@settings(max_examples=100)
@given(st.sampled_from(sorted(DEFAULT_PALETTE)), st.floats(-8, 8))
def test_pure_led_colours_are_named_correctly(name, hue_error):
    import cv2

    hue = (DEFAULT_PALETTE[name] + hue_error) % 360
    hsv = np.full((20, 1, 3), (round(hue / 2) % 180, 255, 255), np.uint8)
    bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR).reshape(-1, 3)
    assert classify_color(bgr, {}, DEFAULT_PALETTE) == name
