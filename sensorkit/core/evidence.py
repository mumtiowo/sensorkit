"""Write-once evidence store for test and calibration runs.

Each run gets its own folder under .sensorkit/runs/<run_id>/ that is never
overwritten. An append-only index lists every run.
"""

from __future__ import annotations

import csv
import json
import math
import secrets
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .config import state_dir

LIGHT_COLORS = {"red": (60, 60, 235), "yellow": (40, 210, 245), "green": (90, 220, 90)}


def runs_dir(root: Path) -> Path:
    path = state_dir(root) / "runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_run_id(kind: str, name: str) -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{name}-{secrets.token_hex(2)}"


def _clean(obj: Any) -> Any:
    """Drop private keys (prefixed with _) and make values JSON serialisable."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        value = float(obj)
        # NaN and +/-inf are not valid JSON; store them as null so every
        # result.json can be read by a strict parser.
        return None if (math.isnan(value) or math.isinf(value)) else value
    return obj


def save_run(root: Path, run_id: str, record: dict[str, Any], measurement: dict[str, Any] | None) -> Path:
    folder = runs_dir(root) / run_id
    folder.mkdir(parents=False, exist_ok=False)
    files = []
    if measurement is not None:
        files += _save_images(folder, measurement, record)
        files += _save_samples(folder, measurement)
    record = dict(record)
    record["run_id"] = run_id
    record["evidence_files"] = [str((folder / f).relative_to(root)).replace("\\", "/") for f in files]
    with (folder / "result.json").open("x", encoding="utf-8") as fh:
        json.dump(_clean(record), fh, indent=2)
    index_entry = {
        "run_id": run_id,
        "kind": record.get("kind"),
        "app": record.get("app"),
        "contract": record.get("contract", {}).get("id") if record.get("contract") else None,
        "contract_version": record.get("contract", {}).get("version") if record.get("contract") else None,
        "verdict": record.get("verdict", {}).get("verdict") if isinstance(record.get("verdict"), dict) else None,
        "firmware_hash": record.get("firmware", {}).get("device_hash"),
        "created_at": record.get("created_at"),
    }
    with (runs_dir(root) / "index.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(_clean(index_entry)) + "\n")
    return folder


def load_run(root: Path, run_id: str) -> dict[str, Any]:
    if "/" in run_id or "\\" in run_id or run_id.startswith("."):
        raise ValueError("Invalid run id")
    path = runs_dir(root) / run_id / "result.json"
    if not path.exists():
        raise FileNotFoundError(f"No run {run_id!r}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_runs(root: Path, contract_id: str | None = None, app: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    path = runs_dir(root) / "index.jsonl"
    if not path.exists():
        return []
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if contract_id:
        entries = [e for e in entries if e.get("contract") == contract_id]
    if app:
        entries = [e for e in entries if e.get("app") == app]
    return entries[-limit:][::-1]


# ---------------------------------------------------------------- artefacts


def _save_samples(folder: Path, measurement: dict[str, Any]) -> list[str]:
    samples = measurement.get("_samples") or []
    if not samples:
        return []
    name = "samples.csv"
    with (folder / name).open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if measurement["type"] == "planar_motion":
            writer.writerow(["t_s", "x_cm", "y_cm", "heading_deg"])
            t0 = samples[0][0]
            for t, x, y, th in samples:
                writer.writerow([f"{t - t0:.3f}", f"{x:.2f}", f"{y:.2f}", f"{math.degrees(th):.2f}"])
        else:
            writer.writerow(["t_s", "lit"])
            t0 = samples[0][0]
            for t, state in samples:
                writer.writerow([f"{t - t0:.3f}", state])
    return [name]


def _save_images(folder: Path, measurement: dict[str, Any], record: dict[str, Any]) -> list[str]:
    images = measurement.get("_images") or {}
    files = []
    if "first" in images:
        cv2.imwrite(str(folder / "start.jpg"), images["first"])
        files.append("start.jpg")
    if "last" in images:
        cv2.imwrite(str(folder / "end.jpg"), images["last"])
        files.append("end.jpg")
    verdict = (record.get("verdict") or {}).get("verdict", "")
    if measurement["type"] == "planar_motion" and "last" in images and measurement.get("_plane") is not None:
        cv2.imwrite(str(folder / "overlay.png"), _planar_overlay(images["last"], measurement, record, verdict))
        files.append("overlay.png")
    if measurement["type"] == "light_timing" and measurement.get("valid"):
        cv2.imwrite(str(folder / "timeline.png"), _light_timeline(measurement, record, verdict))
        files.append("timeline.png")
    return files


def _verdict_color(verdict: str) -> tuple[int, int, int]:
    return {"PASS": (90, 220, 90), "FAIL": (60, 60, 235)}.get(verdict, (40, 190, 245))


def _planar_overlay(image: np.ndarray, measurement: dict[str, Any], record: dict[str, Any], verdict: str) -> np.ndarray:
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
        cv2.circle(out, tuple(p), 9, _verdict_color(verdict), 2, cv2.LINE_AA)
    cv2.rectangle(out, (0, 0), (out.shape[1], 44), (20, 12, 28), -1)
    m = measurement.get("metrics", {})
    text = f"{verdict}  "
    for key, label in (("distance_cm", "dist"), ("lateral_cm", "side"), ("heading_error_deg", "head")):
        if m.get(key):
            text += f"{label} {m[key]['value']:+.1f}  "
    cv2.putText(out, text, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, _verdict_color(verdict), 2, cv2.LINE_AA)
    return out


def _light_timeline(measurement: dict[str, Any], record: dict[str, Any], verdict: str) -> np.ndarray:
    segments = measurement["details"].get("segments", [])
    intents = measurement.get("intent_vs_observed", [])
    total = max([s["to_s"] for s in segments] + [i["to_s"] for i in intents] + [1.0])
    width, height = 1000, 260
    img = np.full((height, width, 3), (24, 14, 30), np.uint8)
    x0, x1 = 150, width - 30

    def x(t: float) -> int:
        return int(x0 + (x1 - x0) * t / total)

    def draw_row(y: int, items: list[tuple[float, float, str]], label: str) -> None:
        cv2.putText(img, label, (12, y + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (230, 230, 230), 1, cv2.LINE_AA)
        for a, b, state in items:
            names = [] if state == "dark" else state.split("+")
            if not names:
                cv2.rectangle(img, (x(a), y), (x(b), y + 40), (60, 50, 60), -1)
                continue
            band = 40 // len(names)
            for k, name in enumerate(names):
                color = LIGHT_COLORS.get(name, (200, 200, 200))
                cv2.rectangle(img, (x(a), y + k * band), (x(b), y + (k + 1) * band), color, -1)
            cv2.rectangle(img, (x(a), y), (x(b), y + 40), (20, 10, 20), 1)

    draw_row(60, [(i["from_s"], i["to_s"], i["firmware_event"].lower()) for i in intents], "firmware says")
    draw_row(130, [(s["from_s"], s["to_s"], s["state"]) for s in segments], "camera saw")
    for t in range(0, int(total) + 1):
        cv2.line(img, (x(t), 185), (x(t), 192), (180, 180, 180), 1)
        cv2.putText(img, f"{t}s", (x(t) - 8, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (180, 180, 180), 1, cv2.LINE_AA)
    title = f"{verdict}  {record.get('contract', {}).get('id', '')}"
    cv2.putText(img, title, (12, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, _verdict_color(verdict), 2, cv2.LINE_AA)
    return img
