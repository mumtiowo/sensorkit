"""Orchestrates physical runs: record the camera, drive the device, measure, judge, store evidence."""

from __future__ import annotations

import time
import urllib.request
from pathlib import Path
from typing import Any

from . import contract as contracts
from . import evidence, measurement, verdict
from .camera import CameraError, Recorder, open_source
from .config import load_rig, rig_app, sketch_dir
from .device_link import DeviceError, DeviceLink
from .firmware import firmware_hash, last_build
from .measurement import Capture


class RunError(Exception):
    pass


def device_for(root: Path, app: str, profile: str | None = None) -> tuple[dict[str, Any], dict[str, Any], DeviceLink]:
    rig = load_rig(root, profile)
    entry = rig_app(rig, app)
    return rig, entry, DeviceLink(entry["device_url"], timeout=float(entry.get("timeout_s", 3.0)))


def reset_scene(entry: dict[str, Any]) -> bool:
    """Virtual rig only: put the object back at its start position (a human does this on real hardware)."""
    url = entry.get("reset_url")
    if not url:
        return False
    req = urllib.request.Request(url, data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=5):
        pass
    return True


def capture_run(
    device: DeviceLink,
    camera_spec: Any,
    run_args: dict[str, int],
    *,
    pre_roll_s: float,
    post_roll_s: float,
    max_run_s: float,
    fps: float = 20.0,
) -> tuple[Capture, list[str]]:
    source = open_source(camera_spec)
    recorder = Recorder(source, max_fps=fps)
    recorder.start()
    started = False
    try:
        time.sleep(pre_roll_s)
        if not recorder.frames:
            raise CameraError("The camera delivered no frames. " + "; ".join(recorder.errors[-1:]))
        _, t_start = device.run(run_args["mode"], run_args["a"], run_args.get("b", 0), run_args.get("c", 0))
        started = True
        device.wait_until_idle(max_run_s)
        log = device.log()
        events = log.get("events", [])
        end_ms = max([e["t"] for e in events] + [0])
        t_end = t_start + end_ms / 1000.0
        remaining = t_end + post_roll_s - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
    except BaseException:
        if started:
            try:
                device.stop()
            except DeviceError:
                pass
        raise
    finally:
        frames = recorder.stop()
        source.close()
    return Capture(frames=frames, t_run_start=t_start, t_run_end=t_end, device_log=events, run_args=run_args), recorder.errors


def _firmware_check(root: Path, app: str, rig: dict[str, Any], info: dict[str, Any]) -> dict[str, Any]:
    source = firmware_hash(sketch_dir(root, app))
    build = last_build(root, app, rig["target"]) or {}
    return {
        "device_hash": info.get("firmware_hash"),
        "source_hash": source,
        "last_build_hash": build.get("firmware_hash"),
        "device_runs_current_source": info.get("firmware_hash") == source,
    }


def run_physical_test(
    root: Path, contract_id: str, version: int | None = None, profile: str | None = None, allow_stale_firmware: bool = False
) -> dict[str, Any]:
    contract = contracts.get(root, contract_id, version) if version else contracts.latest_locked(root, contract_id)
    digest = contracts.verify(root, contract)
    app = contract["app"]
    rig, entry, device = device_for(root, app, profile)
    info = device.info()
    fw = _firmware_check(root, app, rig, info)
    if not fw["device_runs_current_source"] and not allow_stale_firmware:
        raise RunError(
            f"The device runs firmware {fw['device_hash']} but the current source is {fw['source_hash']}. "
            "Compile and upload the firmware first, so the result describes the code you changed."
        )
    cfg = contract["measurement"]
    reset_scene(entry)
    capture, camera_errors = capture_run(
        device,
        entry["camera"],
        contract["run"],
        pre_roll_s=float(cfg.get("pre_roll_s", 0.8)),
        post_roll_s=float(cfg.get("post_roll_s", 1.0)),
        max_run_s=float(cfg.get("max_run_s", 15)),
        fps=float(entry.get("fps", 20)),
    )
    measured = measurement.measure(cfg, contract["scene"], capture)
    decision = verdict.evaluate(contract["requirements"], measured)
    run_id = evidence.new_run_id("test", contract_id)
    record = {
        "kind": "test",
        "app": app,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "rig_profile": rig["name"],
        "contract": {
            "id": contract_id,
            "version": contract["version"],
            "sha256": digest,
            "title": contract["title"],
            "run": contract["run"],
            "requirements": contract["requirements"],
        },
        "firmware": fw,
        "device_log": capture.device_log,
        "verdict": decision,
        "measurement": measured,
        "camera_errors": camera_errors[-5:],
    }
    folder = evidence.save_run(root, run_id, record, measured)
    return summarize(evidence.load_run(root, run_id), folder)


def observe(root: Path, app: str, profile: str | None = None, frames: int = 6) -> dict[str, Any]:
    """Look at the scene without moving anything: marker visibility and current pose / light states.

    Use it to set up the camera, and to check accuracy by placing the object at
    positions measured with a tape and comparing.
    """
    from .camera import Detector, decode, fit_plane, marker_pose
    from .config import load_app

    app_cfg = load_app(root, app)
    _, entry, _ = device_for(root, app, profile)
    source = open_source(entry["camera"])
    try:
        shots = []
        for _ in range(frames):
            shots.append(source.read())
            time.sleep(0.05)
    finally:
        source.close()
    scene, cfg = app_cfg["scene"], app_cfg["measurement"]
    detector = Detector(scene.get("dictionary", "DICT_4X4_50"))
    images = [decode(jpeg) for _, jpeg in shots]
    detections = [detector.detect(img) for img in images]
    plane, problems = fit_plane(detections, scene)
    out: dict[str, Any] = {
        "app": app,
        "image_size": list(images[0].shape[1::-1]),
        "markers_seen": sorted({k for d in detections for k in d}),
        "reference_markers_expected": sorted(int(k) for k in scene["reference_markers"]),
        "problems": problems,
    }
    if plane is None:
        return out
    out["reference_size_error_cm"] = round(plane.reference_size_error_cm, 3)
    if cfg["type"] == "planar_motion":
        mid = int(cfg["marker_id"])
        poses = [marker_pose(d[mid], plane) for d in detections if mid in d]
        if not poses:
            out["problems"].append(f"Object marker {mid} not visible.")
        else:
            import math

            import numpy as np

            out["object_pose"] = {
                "x_cm": round(float(np.median([p[0] for p in poses])), 2),
                "y_cm": round(float(np.median([p[1] for p in poses])), 2),
                "heading_deg": round(math.degrees(float(np.median([p[2] for p in poses]))), 2),
                "spread_cm": round(float(np.ptp([p[0] for p in poses]) + np.ptp([p[1] for p in poses])), 3),
            }
    else:
        from .measurement import _light_masks

        import cv2

        masks = _light_masks(plane, cfg["lights"], images[0].shape[:2])
        value = cv2.cvtColor(images[-1], cv2.COLOR_BGR2HSV)[:, :, 2]
        out["light_brightness"] = {name: round(float(cv2.mean(value, mask=mask)[0]), 1) for name, mask in masks.items()}
        out["note"] = f"Lights above {cfg.get('lit_threshold', 150)} count as lit when a light never changes during a run."
    return out


def summarize(record: dict[str, Any], folder: Path | None = None) -> dict[str, Any]:
    m = record.get("measurement", {})
    v = record.get("verdict", {})
    out = {
        "run_id": record["run_id"],
        "verdict": v.get("verdict"),
        "summary": v.get("summary"),
        "contract": f"{record['contract']['id']} v{record['contract']['version']}",
        "checks": v.get("checks", []),
        "intent_vs_observed": m.get("intent_vs_observed", []),
        "problems": m.get("problems", []),
        "warnings": m.get("warnings", []),
        "details": {k: m.get("details", {}).get(k) for k in ("start_pose", "end_pose", "observed_sequence", "expected_sequence") if m.get("details", {}).get(k) is not None},
        "firmware_hash": record.get("firmware", {}).get("device_hash"),
        "evidence": record.get("evidence_files", []),
    }
    if v.get("verdict") == "FAIL":
        out["next_step"] = (
            "Read checks and intent_vs_observed, find the cause in the firmware (app_logic.h / app_config.h), "
            "fix it, then compile_firmware, upload_firmware and run this same locked contract again. "
            "Do not change the contract."
        )
    elif v.get("verdict") == "INCONCLUSIVE":
        out["next_step"] = "Fix the measurement problem (camera view, lighting, marker) and rerun. Do not change firmware based on this result."
    return out
