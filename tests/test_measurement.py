"""Measurement on rendered camera frames with known ground truth."""

import math

from hypothesis import given, settings
from hypothesis import strategies as st

from sensorkit.core.config import load_app
from sensorkit.core.measurement import Capture, measure, segment_states
from sensorkit.sim.render import CarRenderer, LightRenderer


def car_capture(app, path, fps=20.0, t0=100.0):
    r = CarRenderer(app["scene"], 4, 8.0, garage=(115, 35, 26, 22), start=(15, 35))
    frames = [(t0 + i / fps, r.frame(p)) for i, p in enumerate(path)]
    return frames


def test_planar_motion_matches_ground_truth(workspace):
    app = load_app(workspace, "phantom-getaway")
    start, end = (15.0, 35.0, 0.0), (75.0, 30.0, math.radians(-10))
    path = [start] * 20
    for i in range(1, 41):
        a = i / 40
        path.append((start[0] + a * (end[0] - start[0]), start[1] + a * (end[1] - start[1]), a * end[2]))
    path += [end] * 30
    frames = car_capture(app, path)
    cap = Capture(frames=frames, t_run_start=100.0 + 19.5 / 20, t_run_end=100.0 + 60 / 20, device_log=[{"t": 0, "e": "DRIVE_START", "v": 60}])
    m = measure(app["measurement"], app["scene"], cap)
    assert m["valid"], m["problems"]
    assert abs(m["metrics"]["distance_cm"]["value"] - 60) < 0.5
    assert abs(m["metrics"]["lateral_cm"]["value"] - (-5)) < 0.5
    assert abs(m["metrics"]["heading_error_deg"]["value"] - (-10)) < 1.0


def test_lost_marker_is_inconclusive_not_fail(workspace):
    app = load_app(workspace, "phantom-getaway")
    path = [(15, 35, 0)] * 20 + [(400, 400, 0)] * 30  # car leaves the camera view
    cap = Capture(frames=car_capture(app, path), t_run_start=100.9, t_run_end=101.5)
    m = measure(app["measurement"], app["scene"], cap)
    assert not m["valid"]
    assert any("not visible after" in p for p in m["problems"])


def test_light_timing_on_rendered_frames(workspace):
    app = load_app(workspace, "haunted-crossing")
    r = LightRenderer(app["scene"], app["measurement"]["lights"])
    fps, frames, t0 = 20.0, [], 50.0
    def lit_at(t):
        if 0 <= t < 5: return {"green": True}
        if 5 <= t < 7: return {"yellow": True}
        if 7 <= t < 12: return {"red": True}
        return {}
    for i in range(int(14 * fps)):
        t = i / fps - 1.0
        frames.append((t0 + t, r.frame(lit_at(t))))
    log = [{"t": 0, "e": "GREEN", "v": 0}, {"t": 5000, "e": "YELLOW", "v": 1}, {"t": 7000, "e": "RED", "v": 2}, {"t": 12000, "e": "DONE", "v": 0}]
    cap = Capture(frames=frames, t_run_start=t0, t_run_end=t0 + 12, device_log=log, run_args={"mode": 0, "a": 1})
    m = measure(app["measurement"], app["scene"], cap)
    assert m["valid"], m["problems"]
    assert abs(m["metrics"]["green_s"]["value"] - 5) < 0.1
    assert abs(m["metrics"]["yellow_s"]["value"] - 2) < 0.1
    assert abs(m["metrics"]["red_s"]["value"] - 5) < 0.1
    assert m["metrics"]["sequence_ok"]["value"] is True
    assert all(item["matches"] for item in m["intent_vs_observed"])


states = st.sampled_from([frozenset(), frozenset({"red"}), frozenset({"green"}), frozenset({"red", "green"})])


@settings(max_examples=200)
@given(st.lists(states, min_size=1, max_size=60), st.floats(min_value=0.0, max_value=0.5))
def test_segments_cover_the_recording_without_gaps(seq, min_segment):
    times = [i * 0.05 for i in range(len(seq))]
    segments = segment_states(times, seq, min_segment)
    assert segments[0][1] == times[0] and segments[-1][2] == times[-1]
    for (s1, _, b1), (s2, a2, _) in zip(segments, segments[1:]):
        assert b1 == a2, "segments must be contiguous"
        assert s1 != s2, "neighbouring segments must differ"
    for _, a, b in segments[1:]:
        assert b - a >= min_segment or b == times[-1]
