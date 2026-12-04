"""Virtual rig server.

Pretends to be the hardware on the bench:

* each app gets a virtual ESP32 that speaks the SensorKitDevice HTTP protocol
  (``/dev/<app>/info|run|stop|status|log``) and runs the app's real
  ``app_logic.h``, compiled for this PC and "flashed" with ``/sim/flash/<app>``;
* each app gets a virtual phone camera (``/cam/<app>/shot.jpg``) that renders
  the scene with real ArUco markers.

SensorKit talks to it exactly as it talks to real hardware.
Binds to 127.0.0.1 only: it executes the firmware binaries uploaded to it.
"""

from __future__ import annotations

import json
import math
import os
import stat
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import numpy as np

from ..core.config import load_app, load_rig
from .physics import DriveParams, LightModule, Trajectory, simulate_drive
from .render import BenchRenderer, CarRenderer, LightRenderer


class VirtualDevice:
    def __init__(self, app: str, workdir: Path):
        self.app = app
        self.workdir = workdir
        self.lock = threading.RLock()
        self.binary: Path | None = None
        self.firmware_hash: str | None = None
        self.boot_events: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.t0: float | None = None
        self.end_ms = 0
        self.run_args: tuple[int, int, int, int] = (0, 0, 0, 0)
        self.run_counter = 0
        self.flash_counter = 0

    # ---------------------------------------------- firmware
    def _exec(self, *args: Any) -> list[dict[str, Any]]:
        if not self.binary:
            raise RuntimeError("no firmware")
        proc = subprocess.run([str(self.binary), *map(str, args)], capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise RuntimeError(f"firmware exited with {proc.returncode}: {proc.stderr.strip()}")
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def flash(self, data: bytes) -> dict[str, Any]:
        with self.lock:
            self.flash_counter += 1
            suffix = ".exe" if os.name == "nt" else ""
            path = self.workdir / f"{self.app}-{self.flash_counter}{suffix}"
            path.write_bytes(data)
            path.chmod(path.stat().st_mode | stat.S_IEXEC)
            self.binary = path
            self.firmware_hash = self._exec("info")[0]["firmware_hash"]
            self.boot_events = self._exec("boot")
            self.events, self.t0, self.end_ms = [], None, 0
            self.on_boot()
            return {"ok": True, "app": self.app, "firmware_hash": self.firmware_hash}

    def on_boot(self) -> None:
        pass

    # ---------------------------------------------- protocol
    def elapsed_ms(self) -> float:
        return (time.monotonic() - self.t0) * 1000.0 if self.t0 else 0.0

    def busy(self) -> bool:
        return self.t0 is not None and self.elapsed_ms() < self.end_ms

    def info(self) -> dict[str, Any]:
        return {"device": f"virtual-{self.app}", "app": self.app, "firmware_hash": self.firmware_hash or "none", "protocol": 1}

    def state(self) -> str:
        elapsed = self.elapsed_ms()
        current = "IDLE"
        for e in self.boot_events + self.events:
            if e["type"] == "state" and (e in self.boot_events or e["t"] <= elapsed):
                current = e["s"]
        return current

    def status(self) -> dict[str, Any]:
        with self.lock:
            return {"busy": self.busy(), "state": self.state(), "run": self.run_counter, "run_ms": int(self.elapsed_ms())}

    def log(self) -> dict[str, Any]:
        with self.lock:
            elapsed = self.elapsed_ms()
            events = [{"t": e["t"], "e": e["e"], "v": e["v"]} for e in self.events if e["type"] == "log" and e["t"] <= elapsed]
            return {"run": self.run_counter, "run_ms": int(elapsed), "busy": self.busy(), "overflow": False, "events": events}

    def run(self, mode: int, a: int, b: int, c: int) -> tuple[int, dict[str, Any]]:
        with self.lock:
            if not self.binary:
                return 503, {"ok": False, "error": "no firmware flashed"}
            if self.busy():
                return 409, {"ok": False, "error": "busy"}
            events = self._exec("run", mode, a, b, c)
            if any(e["type"] == "rejected" for e in events):
                return 400, {"ok": False, "error": "arguments rejected by firmware"}
            self.on_run_start()
            self.events = events
            self.end_ms = next(e["t"] for e in events if e["type"] == "end")
            self.run_args = (mode, a, b, c)
            self.t0 = time.monotonic()
            self.run_counter += 1
            self.on_run_started()
            return 200, {"ok": True, "run": self.run_counter}

    def stop(self) -> dict[str, Any]:
        with self.lock:
            if self.busy():
                stop_at = max(1, int(self.elapsed_ms()))
                mode, a, b, c = self.run_args
                self.events = self._exec("run", mode, a, b, c, stop_at)
                self.end_ms = next(e["t"] for e in self.events if e["type"] == "end")
                self.on_stopped()
            return {"ok": True}

    def on_run_start(self) -> None:
        pass

    def on_run_started(self) -> None:
        pass

    def on_stopped(self) -> None:
        pass

    def levels(self) -> dict[int, int]:
        elapsed = self.elapsed_ms()
        out: dict[int, int] = {}
        for e in self.boot_events:
            if e["type"] == "out":
                out[e["ch"]] = e["v"]
        for e in self.events:
            if e["type"] == "out" and e["t"] <= elapsed:
                out[e["ch"]] = e["v"]
        return out

    def frame(self) -> bytes:
        raise NotImplementedError


class CarDevice(VirtualDevice):
    def __init__(self, app: str, workdir: Path, app_cfg: dict[str, Any], sim_cfg: dict[str, Any]):
        super().__init__(app, workdir)
        self.start_pose = tuple(sim_cfg.get("start_pose", [15.0, 35.0, 0.0]))
        self.start_pose = (self.start_pose[0], self.start_pose[1], math.radians(self.start_pose[2]))
        self.params = DriveParams.from_dict(sim_cfg.get("drive"))
        self.rng = np.random.default_rng(int(sim_cfg.get("seed", 7)))
        meas = app_cfg["measurement"]
        self.renderer = CarRenderer(
            app_cfg["scene"], int(meas["marker_id"]), float(meas.get("marker_size_cm", 8)),
            garage=tuple(sim_cfg.get("garage", [115, 35, 26, 22])), start=tuple(self.start_pose[:2]),
            seed=int(sim_cfg.get("seed", 7)),
        )
        self.rest = self.start_pose
        self.trajectory: Trajectory | None = None
        self._run_rng_state = None

    def pose(self) -> tuple[float, float, float]:
        if self.trajectory is not None and self.t0 is not None:
            return self.trajectory.pose_at(self.elapsed_ms() / 1000.0)
        return self.rest

    def reset(self) -> None:
        with self.lock:
            if self.busy():
                raise RuntimeError("cannot reset while the car is moving")
            self.rest = self.start_pose
            self.trajectory = None
            self.t0 = None

    def on_run_start(self) -> None:
        self.rest = self.pose()
        self._run_seed = int(self.rng.integers(0, 2**31))

    def on_run_started(self) -> None:
        self.trajectory = simulate_drive(self.events, self.rest, self.params, np.random.default_rng(self._run_seed))

    def on_stopped(self) -> None:
        self.trajectory = simulate_drive(self.events, self.rest, self.params, np.random.default_rng(self._run_seed))

    def frame(self) -> bytes:
        with self.lock:
            pose = self.pose()
        return self.renderer.frame(pose)


class LightDevice(VirtualDevice):
    def __init__(self, app: str, workdir: Path, app_cfg: dict[str, Any], sim_cfg: dict[str, Any]):
        super().__init__(app, workdir)
        self.module = LightModule(channels=sim_cfg.get("channels", {"red": 0, "yellow": 1, "green": 2}),
                                  active_low=bool(sim_cfg.get("active_low", False)))
        self.renderer = LightRenderer(app_cfg["scene"], app_cfg["measurement"]["lights"], seed=int(sim_cfg.get("seed", 11)))

    def frame(self) -> bytes:
        with self.lock:
            lit = self.module.lit(self.levels())
        return self.renderer.frame(lit)


BENCH_BOUNDS = (-6, -6, 66, 46)


class ServoDevice(VirtualDevice):
    """A hobby servo arm. Channel 0 is the pulse width in microseconds; the arm slews towards
    the angle that pulse means for *this* servo (``pulse_range_us``), not what the firmware assumes."""

    def __init__(self, app: str, workdir: Path, app_cfg: dict[str, Any], sim_cfg: dict[str, Any]):
        super().__init__(app, workdir)
        meas = app_cfg["measurement"]
        self.pivot = tuple(float(v) for v in meas["pivot"])
        self.zero = math.radians(float(meas.get("zero_deg", 0.0)))
        self.marker_id, self.marker_size = int(meas["marker_id"]), float(meas.get("marker_size_cm", 5))
        self.arm_cm = float(sim_cfg.get("arm_cm", 18))
        self.us_min, self.us_max = (float(v) for v in sim_cfg.get("pulse_range_us", [500, 2500]))
        self.slew = float(sim_cfg.get("slew_deg_s", 400))
        self.rest = 90.0
        self.renderer = BenchRenderer(app_cfg["scene"], BENCH_BOUNDS, app_cfg.get("title", app).upper(), seed=int(sim_cfg.get("seed", 5)))

    def angle_for(self, pulse_us: int) -> float | None:
        if pulse_us <= 0:
            return None  # no pulse: the servo holds where it is
        return min(180.0, max(0.0, (pulse_us - self.us_min) / (self.us_max - self.us_min) * 180.0))

    def on_boot(self) -> None:
        for e in self.boot_events:
            if e["type"] == "out" and e["ch"] == 0 and self.angle_for(e["v"]) is not None:
                self.rest = self.angle_for(e["v"])

    def angle_now(self) -> float:
        if self.t0 is None:
            return self.rest
        elapsed = self.elapsed_ms()
        angle, target, last = self.rest, None, 0.0
        for e in self.events:
            if e["type"] != "out" or e["ch"] != 0 or e["t"] > elapsed:
                continue
            angle = self._slew(angle, target, (e["t"] - last) / 1000.0)
            target, last = self.angle_for(e["v"]), float(e["t"])
        return self._slew(angle, target, (elapsed - last) / 1000.0)

    def _slew(self, angle: float, target: float | None, dt: float) -> float:
        if target is None:
            return angle
        step = self.slew * max(dt, 0.0)
        return target if abs(target - angle) <= step else angle + math.copysign(step, target - angle)

    def on_run_start(self) -> None:
        self.rest = self.angle_now()

    def frame(self) -> bytes:
        with self.lock:
            angle = math.radians(self.angle_now())
        return self.renderer.frame(lambda r, img: r.arm(img, self.pivot, self.zero + angle, self.arm_cm, self.marker_id, self.marker_size))


class RgbDevice(VirtualDevice):
    """An RGB LED on channels 0, 1, 2. ``swap_red_green`` models an LED whose first two legs are G, R."""

    OFF = (35, 30, 40)

    def __init__(self, app: str, workdir: Path, app_cfg: dict[str, Any], sim_cfg: dict[str, Any]):
        super().__init__(app, workdir)
        self.region = next(iter(app_cfg["measurement"]["regions"].values()))
        self.swap = bool(sim_cfg.get("swap_red_green", False))
        self.renderer = BenchRenderer(app_cfg["scene"], BENCH_BOUNDS, app_cfg.get("title", app).upper(), seed=int(sim_cfg.get("seed", 6)))

    def color(self) -> tuple[int, int, int]:
        levels = self.levels()
        first, second, blue = (max(0, min(255, levels.get(ch, 0))) for ch in (0, 1, 2))
        red, green = (second, first) if self.swap else (first, second)
        if not (red or green or blue):
            return self.OFF
        return (max(blue, self.OFF[0]), max(green, self.OFF[1]), max(red, self.OFF[2]))

    def frame(self) -> bytes:
        with self.lock:
            bgr = self.color()
        radius = float(self.region.get("radius_cm", 2.0)) * 1.5
        return self.renderer.frame(lambda r, img: r.led(img, self.region["center"], radius, bgr))


class SegmentDevice(VirtualDevice):
    """A one-digit 7-segment display on channels 0..6. ``reversed`` models a module wired g..a."""

    def __init__(self, app: str, workdir: Path, app_cfg: dict[str, Any], sim_cfg: dict[str, Any]):
        super().__init__(app, workdir)
        self.digit = app_cfg["measurement"]["digits"][0]
        self.reversed = bool(sim_cfg.get("reversed", False))
        self.renderer = BenchRenderer(app_cfg["scene"], BENCH_BOUNDS, app_cfg.get("title", app).upper(), seed=int(sim_cfg.get("seed", 8)))

    def lit(self) -> str:
        levels = self.levels()
        order = "gfedcba" if self.reversed else "abcdefg"
        return "".join(order[ch] for ch in range(7) if levels.get(ch, 0))

    def frame(self) -> bytes:
        with self.lock:
            lit = self.lit()
        return self.renderer.frame(lambda r, img: r.seven_segment(img, self.digit, lit))


DEVICE_KINDS = {
    "car": CarDevice,
    "lights": LightDevice,
    "servo": ServoDevice,
    "rgb": RgbDevice,
    "segments": SegmentDevice,
}


class Rig:
    def __init__(self, root: Path, profile: str = "virtual"):
        rig = load_rig(root, profile)
        sim = rig.get("sim") or {}
        self.port = int(sim.get("port", 8765))
        self.workdir = Path(tempfile.mkdtemp(prefix="sensorkit-rig-"))
        self.devices: dict[str, VirtualDevice] = {}
        for app, sim_cfg in (sim.get("apps") or {}).items():
            app_cfg = load_app(root, app)
            kind = sim_cfg.get("kind")
            if kind not in DEVICE_KINDS:
                raise ValueError(f"Unknown sim kind {kind!r} for {app}. Available: {sorted(DEVICE_KINDS)}")
            self.devices[app] = DEVICE_KINDS[kind](app, self.workdir, app_cfg, sim_cfg)


def make_handler(rig: Rig):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SensorKitRig/0.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # keep the console quiet
            pass

        def _json(self, code: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _route(self, method: str) -> None:
            url = urlparse(self.path)
            parts = [p for p in url.path.split("/") if p]
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if not parts:
                    return self._json(200, {"rig": "sensorkit-virtual", "apps": sorted(rig.devices)})
                if parts[0] == "sim" and parts[1:] == ["state"]:
                    return self._json(200, {app: {**d.status(), **d.info()} for app, d in rig.devices.items()})
                if len(parts) < 3:
                    return self._json(404, {"ok": False, "error": "not found"})
                area = parts[0]
                # /dev/<app>/<action>, /cam/<app>/shot.jpg, /sim/<action>/<app>
                app, action = (parts[2], parts[1]) if area == "sim" else (parts[1], parts[2])
                device = rig.devices.get(app)
                if device is None:
                    return self._json(404, {"ok": False, "error": f"unknown app {app}"})
                if area == "dev":
                    if action == "info":
                        return self._json(200, device.info())
                    if action == "status":
                        return self._json(200, device.status())
                    if action == "log":
                        return self._json(200, device.log())
                    if action == "stop":
                        return self._json(200, device.stop())
                    if action == "run":
                        if method != "POST":
                            return self._json(405, {"ok": False, "error": "use POST"})
                        code, body = device.run(*(int(query.get(k, 0)) for k in ("mode", "a", "b", "c")))
                        return self._json(code, body)
                if area == "cam" and action == "shot.jpg":
                    data = device.frame()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return None
                if area == "sim" and method == "POST":
                    if action == "flash":
                        length = int(self.headers.get("Content-Length", 0))
                        return self._json(200, device.flash(self.rfile.read(length)))
                    if action == "reset" and isinstance(device, CarDevice):
                        device.reset()
                        return self._json(200, {"ok": True})
                return self._json(404, {"ok": False, "error": "not found"})
            except Exception as exc:  # noqa: BLE001 - report errors to the client
                return self._json(500, {"ok": False, "error": str(exc)})

        def do_GET(self) -> None:  # noqa: N802
            self._route("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._route("POST")

    return Handler


def serve(root: Path, profile: str = "virtual", port: int | None = None) -> ThreadingHTTPServer:
    rig = Rig(root, profile)
    server = ThreadingHTTPServer(("127.0.0.1", port or rig.port), make_handler(rig))
    server.daemon_threads = True
    server.rig = rig  # type: ignore[attr-defined]
    return server


def start_in_thread(root: Path, profile: str = "virtual", port: int | None = None) -> ThreadingHTTPServer:
    server = serve(root, profile, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
