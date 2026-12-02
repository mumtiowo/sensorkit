"""Physics models driven by the firmware's output timeline."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class DriveParams:
    """A cheap two-motor car. Defaults model a right motor ~11% weaker than the left."""

    vmax_cm_s: float = 60.0  # wheel speed at PWM 255 for a gain of 1.0
    deadband_pwm: float = 40.0  # below this the motor does not turn
    gain_left: float = 1.0
    gain_right: float = 0.893
    track_cm: float = 13.0
    tau_up_s: float = 0.12  # spin-up time constant
    tau_down_s: float = 0.05  # braking time constant
    run_gain_noise: float = 0.006  # per-run battery/traction variation (both wheels)
    run_ratio_noise: float = 0.0015  # per-run left/right mismatch variation
    bounds: tuple[float, float, float, float] = (2.0, 2.0, 128.0, 68.0)  # xmin, ymin, xmax, ymax walls (cm)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "DriveParams":
        params = cls()
        for key, value in (data or {}).items():
            if hasattr(params, key):
                setattr(params, key, tuple(value) if key == "bounds" else value)
        return params


def channel_timeline(events: list[dict[str, Any]], channel: int) -> list[tuple[int, int]]:
    return [(e["t"], e["v"]) for e in events if e.get("type") == "out" and e.get("ch") == channel]


def value_at(timeline: list[tuple[int, int]], t_ms: float, default: int = 0) -> int:
    value = default
    for t, v in timeline:
        if t <= t_ms:
            value = v
        else:
            break
    return value


@dataclass
class Trajectory:
    t: np.ndarray  # seconds from run start
    x: np.ndarray
    y: np.ndarray
    th: np.ndarray
    hit_wall: bool = False

    def pose_at(self, t: float) -> tuple[float, float, float]:
        if t <= self.t[0]:
            return float(self.x[0]), float(self.y[0]), float(self.th[0])
        if t >= self.t[-1]:
            return float(self.x[-1]), float(self.y[-1]), float(self.th[-1])
        i = int(np.searchsorted(self.t, t))
        a = (t - self.t[i - 1]) / (self.t[i] - self.t[i - 1])
        return (
            float(self.x[i - 1] + a * (self.x[i] - self.x[i - 1])),
            float(self.y[i - 1] + a * (self.y[i] - self.y[i - 1])),
            float(self.th[i - 1] + a * (self.th[i] - self.th[i - 1])),
        )

    @property
    def end_time(self) -> float:
        return float(self.t[-1])


def simulate_drive(
    events: list[dict[str, Any]],
    start: tuple[float, float, float],
    params: DriveParams,
    rng: np.random.Generator,
    left_ch: int = 0,
    right_ch: int = 1,
    dt: float = 0.005,
    settle_s: float = 1.0,
) -> Trajectory:
    left_tl, right_tl = channel_timeline(events, left_ch), channel_timeline(events, right_ch)
    last_event = max([e["t"] for e in events] + [0]) / 1000.0
    common = 1.0 + rng.normal(0.0, params.run_gain_noise)
    ratio = 1.0 + rng.normal(0.0, params.run_ratio_noise)
    gl = params.gain_left * common * ratio
    gr = params.gain_right * common / ratio

    def target(pwm: int, gain: float) -> float:
        mag = max(0.0, abs(pwm) - params.deadband_pwm) / (255.0 - params.deadband_pwm)
        return math.copysign(mag * params.vmax_cm_s * gain, pwm) if pwm else 0.0

    steps = int((last_event + settle_s) / dt) + 1
    ts, xs, ys, ths = np.zeros(steps), np.zeros(steps), np.zeros(steps), np.zeros(steps)
    x, y, th = start
    vl = vr = 0.0
    xmin, ymin, xmax, ymax = params.bounds
    hit = False
    for i in range(steps):
        t = i * dt
        ts[i], xs[i], ys[i], ths[i] = t, x, y, th
        tl = target(value_at(left_tl, t * 1000.0), gl)
        tr = target(value_at(right_tl, t * 1000.0), gr)
        vl += (tl - vl) * dt / (params.tau_up_s if abs(tl) > abs(vl) else params.tau_down_s)
        vr += (tr - vr) * dt / (params.tau_up_s if abs(tr) > abs(vr) else params.tau_down_s)
        if hit:
            continue
        v = (vl + vr) / 2.0
        omega = (vr - vl) / params.track_cm
        nx, ny = x + v * math.cos(th) * dt, y + v * math.sin(th) * dt
        if not (xmin <= nx <= xmax and ymin <= ny <= ymax):
            hit = True
            continue
        x, y, th = nx, ny, th + omega * dt
    return Trajectory(ts, xs, ys, ths, hit_wall=hit)


@dataclass
class LightModule:
    """Three LEDs. With active_low=True a LED lights when its pin is LOW (common-anode module)."""

    channels: dict[str, int] = field(default_factory=lambda: {"red": 0, "yellow": 1, "green": 2})
    active_low: bool = False

    def lit(self, levels: dict[int, int]) -> dict[str, bool]:
        out = {}
        for name, ch in self.channels.items():
            level = levels.get(ch, 0)
            out[name] = (level == 0) if self.active_low else (level != 0)
        return out
