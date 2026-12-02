"""Browser dashboard that sits beside Kiro: live camera, contract approval, results, emergency stop.

Binds to 127.0.0.1. State-changing requests need the X-SensorKit header, which
a cross-site form cannot send, so other websites cannot approve contracts.
"""

from __future__ import annotations

import json
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import cv2

from ..core import contract, evidence, runner
from ..core.camera import CameraError, Detector, decode, encode, open_source
from ..core.config import list_apps, load_app, load_rig
from ..core.device_link import DeviceError

STATIC = Path(__file__).parent / "index.html"
SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")


class Dashboard:
    def __init__(self, root: Path):
        self.root = root
        self._sources: dict[str, Any] = {}
        self._lock = threading.Lock()

    def state(self) -> dict[str, Any]:
        rig = load_rig(self.root)
        apps = []
        for name in list_apps(self.root):
            cfg = load_app(self.root, name)
            entry: dict[str, Any] = {"name": name, "title": cfg.get("title"), "measurement": cfg["measurement"]["type"]}
            try:
                _, _, device = runner.device_for(self.root, name)
                device.timeout = 1.0
                entry["device"] = {**device.info(), **device.status()}
            except (DeviceError, Exception) as exc:  # noqa: BLE001
                entry["device"] = {"error": str(exc)}
            apps.append(entry)
        return {
            "rig": {"name": rig["name"], "target": rig["target"]},
            "apps": apps,
            "contracts": contract.list_all(self.root),
            "runs": evidence.list_runs(self.root, limit=30),
        }

    def camera(self, app: str) -> bytes:
        _, entry, _ = runner.device_for(self.root, app)
        with self._lock:
            source = self._sources.get(app)
            if source is None:
                source = self._sources[app] = open_source(entry["camera"])
        _, jpeg = source.read()
        image = decode(jpeg)
        scene = load_app(self.root, app)["scene"]
        found = Detector(scene.get("dictionary", "DICT_4X4_50")).detect(image)
        for marker_id, corners in found.items():
            pts = corners.astype(int)
            cv2.polylines(image, [pts], True, (0, 200, 255), 2)
            cv2.putText(image, str(marker_id), tuple(pts[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 255), 2)
        return encode(image, 75)


def make_handler(dash: Dashboard):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send(self, code: int, data: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code: int, body: Any) -> None:
            self._send(code, json.dumps(body).encode(), "application/json")

        def do_GET(self) -> None:  # noqa: N802
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            try:
                if not parts:
                    return self._send(200, STATIC.read_bytes(), "text/html; charset=utf-8")
                if parts == ["api", "state"]:
                    return self._json(200, dash.state())
                if len(parts) == 3 and parts[:2] == ["api", "run"] and SAFE_NAME.match(parts[2]):
                    return self._json(200, evidence.load_run(dash.root, parts[2]))
                if len(parts) == 3 and parts[:2] == ["api", "camera"] and SAFE_NAME.match(parts[2]):
                    return self._send(200, dash.camera(parts[2].removesuffix(".jpg")), "image/jpeg")
                if len(parts) == 3 and parts[0] == "evidence" and SAFE_NAME.match(parts[1]) and SAFE_NAME.match(parts[2]):
                    path = evidence.runs_dir(dash.root) / parts[1] / parts[2]
                    if path.is_file():
                        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                        return self._send(200, path.read_bytes(), ctype)
                return self._json(404, {"error": "not found"})
            except (CameraError, DeviceError, FileNotFoundError) as exc:
                return self._json(503, {"error": str(exc)})

        def do_POST(self) -> None:  # noqa: N802
            if self.headers.get("X-SensorKit") != "1":
                return self._json(403, {"error": "missing X-SensorKit header"})
            parts = [p for p in urlparse(self.path).path.split("/") if p]
            length = int(self.headers.get("Content-Length", 0) or 0)
            body = json.loads(self.rfile.read(length) or b"{}") if length else {}
            try:
                if parts == ["api", "approve"]:
                    c = contract.lock(dash.root, body["id"], int(body["version"]), str(body.get("approved_by", "")))
                    return self._json(200, {"ok": True, "sha256": c["lock"]["sha256"]})
                if len(parts) == 3 and parts[:2] == ["api", "stop"]:
                    _, _, device = runner.device_for(dash.root, parts[2])
                    return self._json(200, device.stop())
                return self._json(404, {"error": "not found"})
            except (contract.ContractError, DeviceError, KeyError, ValueError) as exc:
                return self._json(400, {"ok": False, "error": str(exc)})

    return Handler


def serve(root: Path, port: int = 8780) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(Dashboard(root)))
    server.daemon_threads = True
    return server
