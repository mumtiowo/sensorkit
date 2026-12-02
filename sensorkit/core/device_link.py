"""HTTP client for devices that speak the SensorKitDevice protocol (real ESP32 or the virtual rig)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class DeviceError(Exception):
    pass


class DeviceLink:
    def __init__(self, base_url: str, timeout: float = 3.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, method: str, path: str, params: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        url = f"{self.base_url}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read() or b"{}")
            except json.JSONDecodeError:
                body = {"error": exc.reason}
            return exc.code, body
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            raise DeviceError(f"Device at {self.base_url} is not reachable: {exc}") from exc

    def info(self) -> dict[str, Any]:
        code, body = self._request("GET", "/info")
        if code != 200:
            raise DeviceError(f"/info returned {code}: {body}")
        return body

    def status(self) -> dict[str, Any]:
        code, body = self._request("GET", "/status")
        if code != 200:
            raise DeviceError(f"/status returned {code}: {body}")
        return body

    def log(self) -> dict[str, Any]:
        code, body = self._request("GET", "/log")
        if code != 200:
            raise DeviceError(f"/log returned {code}: {body}")
        return body

    def run(self, mode: int, a: int, b: int = 0, c: int = 0) -> tuple[dict[str, Any], float]:
        """Start a run. Returns the response and the estimated monotonic start time."""
        t0 = time.monotonic()
        code, body = self._request("POST", "/run", {"mode": mode, "a": a, "b": b, "c": c})
        t1 = time.monotonic()
        if code != 200 or not body.get("ok"):
            raise DeviceError(f"Device refused the run ({code}): {body.get('error', body)}")
        return body, (t0 + t1) / 2.0

    def stop(self) -> dict[str, Any]:
        code, body = self._request("POST", "/stop")
        if code != 200:
            raise DeviceError(f"/stop returned {code}: {body}")
        return body

    def wait_until_idle(self, timeout_s: float, poll_s: float = 0.05) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            status = self.status()
            if not status.get("busy"):
                return status
            time.sleep(poll_s)
        raise DeviceError(f"Device still busy after {timeout_s:.1f}s")
