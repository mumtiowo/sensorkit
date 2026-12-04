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
from .evidence_draw import LIGHT_COLORS, light_timeline, planar_overlay, verdict_color  # noqa: F401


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


def _measure_type(measurement: dict[str, Any]):
    from . import measurement as measurements  # importing registers every measurement type

    try:
        return measurements.get_type(measurement.get("type"))
    except ValueError:
        return None


def _save_samples(folder: Path, measurement: dict[str, Any]) -> list[str]:
    samples = measurement.get("_samples") or []
    measure_type = _measure_type(measurement)
    if not samples or measure_type is None or measure_type.samples is None:
        return []
    header, rows = measure_type.samples(measurement)
    if not rows:
        return []
    name = "samples.csv"
    with (folder / name).open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)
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
    measure_type = _measure_type(measurement)
    if measure_type is not None and measure_type.images is not None:
        for name, image in measure_type.images(measurement, record, verdict).items():
            cv2.imwrite(str(folder / name), image)
            files.append(name)
    return files


# Older names, kept for anything that imported them from here.
_verdict_color = verdict_color
_planar_overlay = planar_overlay
_light_timeline = light_timeline