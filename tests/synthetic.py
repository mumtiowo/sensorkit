"""Synthetic camera recordings for measurement tests: rendered frames with real ArUco markers."""

from __future__ import annotations

from sensorkit.core.measurement import Capture
from sensorkit.sim.render import BenchRenderer

# A 60 x 40 cm bench with 6 cm reference markers in the corners, +y up.
SCENE = {
    "dictionary": "DICT_4X4_50",
    "reference_marker_size_cm": 6,
    "reference_markers": {"0": [0, 0], "1": [60, 0], "2": [60, 40], "3": [0, 40]},
}
BOUNDS = (-6, -6, 66, 46)
T0 = 100.0


def record(draw_at, seconds: float, fps: float = 20.0, pre_s: float = 1.0, post_s: float = 1.0, run_s: float | None = None, log=None, run_args=None):
    """Render ``draw_at(t)(renderer, img)`` for t from -pre_s to seconds+post_s (t = 0 is run start)."""
    renderer = BenchRenderer(SCENE, BOUNDS, "TEST BENCH")
    frames = []
    n = int((pre_s + seconds + post_s) * fps)
    for i in range(n):
        t = i / fps - pre_s
        frames.append((T0 + t, renderer.frame(draw_at(t))))
    return Capture(
        frames=frames,
        t_run_start=T0,
        t_run_end=T0 + (run_s if run_s is not None else seconds),
        device_log=log or [],
        run_args=run_args or {"mode": 0, "a": 1},
    )
