"""``display_text``: read the text on an OLED / LCD screen with OCR (Tesseract).

Tesseract is optional. Install it once (Windows: ``winget install UB-Mannheim.TesseractOCR``,
macOS: ``brew install tesseract``, Linux: ``apt install tesseract-ocr``) and
``pip install sensorkit[ocr]``. Without it the measurement is INCONCLUSIVE with
a setup message, never FAIL.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .. import evidence_draw as draw
from ..camera import decode
from ..measure_base import (
    Capture,
    MeasureType,
    _metric,
    rectify,
    register,
    require_coverage,
    segment_states,
    start_plane,
    tokens_of,
    window_segments,
)

WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


class OcrUnavailable(Exception):
    pass


def tesseract():
    """Return a configured pytesseract module, or raise OcrUnavailable with how to fix it."""
    try:
        import pytesseract
    except ImportError as exc:
        raise OcrUnavailable("The Python package pytesseract is not installed: pip install sensorkit[ocr]") from exc
    cmd = os.environ.get("SENSORKIT_TESSERACT") or shutil.which("tesseract") or (str(WINDOWS_DEFAULT) if WINDOWS_DEFAULT.exists() else None)
    if not cmd:
        raise OcrUnavailable(
            "Tesseract OCR is not installed (Windows: winget install UB-Mannheim.TesseractOCR). "
            "Or set SENSORKIT_TESSERACT to tesseract.exe."
        )
    pytesseract.pytesseract.tesseract_cmd = cmd
    return pytesseract


def normalise(text: str, cfg: dict[str, Any]) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not cfg.get("case_sensitive", False):
        text = text.upper()
    allowed = cfg.get("whitelist")
    if allowed:
        keep = set(allowed if cfg.get("case_sensitive", False) else allowed.upper()) | {" "}
        text = "".join(ch for ch in text if ch in keep).strip()
    return text


def prepare(region: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    """Grey, upscaled, binarised with dark text on a white background (what Tesseract reads best)."""
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    if gray.shape[0] < 60:
        scale = 60.0 / gray.shape[0]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    invert = cfg.get("invert", "auto")
    if invert is True or (invert == "auto" and float(binary.mean()) < 127):
        binary = 255 - binary
    return cv2.copyMakeBorder(binary, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)


def _signature(binary: np.ndarray) -> bytes:
    small = cv2.resize(binary, (48, 16), interpolation=cv2.INTER_AREA)
    return (small > 127).tobytes()


def read_text(ocr, binary: np.ndarray, cfg: dict[str, Any]) -> str:
    if float((binary < 128).mean()) < 0.003:
        return ""  # nothing dark on the page: the screen is blank
    config = f"--psm {int(cfg.get('psm', 7))}"
    if cfg.get("whitelist"):
        config += f" -c tessedit_char_whitelist={cfg['whitelist']}"
    return normalise(ocr.image_to_string(binary, lang=cfg.get("language", "eng"), config=config), cfg)


def _text_metrics(cfg):
    metrics = {"texts_seen": "count", "blank_s": "s"}
    if "expected_final" in cfg:
        metrics.update({"final_text_ok": "bool", "final_match_pct": "%"})
    if "expected_sequence" in cfg:
        metrics["sequence_ok"] = "bool"
    return metrics


def measure_display_text(cfg: dict[str, Any], scene: dict[str, Any], capture: Capture) -> dict[str, Any]:
    metric_names = _text_metrics(cfg)
    result, detections, images, plane, stats = start_plane("display_text", cfg, scene, capture, metric_names)
    if plane is None:
        return result
    try:
        ocr = tesseract()
    except OcrUnavailable as exc:
        result["problems"].append(str(exc))
        return result
    if not require_coverage(result, capture):
        return result
    box = [float(v) for v in cfg["region"]]
    ppc = float(cfg.get("px_per_cm", 40))
    every = 1.0 / float(cfg.get("ocr_fps", 4))
    cache: dict[bytes, str] = {}
    times, texts = [], []
    last_t = -1e9
    for t, jpeg in capture.frames:
        if t - last_t < every:
            continue
        last_t = t
        binary = prepare(rectify(decode(jpeg), plane, box, ppc), cfg)
        key = _signature(binary)
        if key not in cache:
            cache[key] = read_text(ocr, binary, cfg)
        times.append(t)
        texts.append(cache[key])
    result["_samples"] = list(zip(times, texts))
    result["details"]["ocr_calls"] = len(cache)
    if len(times) < 2:
        result["problems"].append("Too few frames were read; lower ocr_fps or record longer.")
        return result
    window = window_segments(
        segment_states(times, texts, float(cfg.get("min_segment_s", 0.3))),
        capture.t_run_start,
        capture.t_run_end + float(cfg.get("settle_s", 0.3)),
    )
    tokens = tokens_of(window, skip=("",))
    timing_u = every + float(cfg.get("timing_uncertainty_s", 0.08))
    final = tokens[-1] if tokens else ""
    metrics: dict[str, Any] = {
        "texts_seen": _metric(len(tokens), 0.0, "count"),
        "blank_s": _metric(sum(b - a for s, a, b in window if s == ""), timing_u, "s"),
    }
    if "expected_final" in cfg:
        want = normalise(str(cfg["expected_final"]), cfg)
        metrics["final_text_ok"] = _metric(final == want, 0.0, "bool")
        metrics["final_match_pct"] = _metric(100.0 * difflib.SequenceMatcher(None, final, want).ratio(), 0.0, "%")
    if "expected_sequence" in cfg:
        metrics["sequence_ok"] = _metric(tokens == [normalise(str(v), cfg) for v in cfg["expected_sequence"]], 0.0, "bool")
    result["metrics"] = metrics
    result["details"].update(
        {
            "observed_texts": tokens,
            "final_text": final,
            "segments": [{"state": s, "from_s": round(a, 3), "to_s": round(b, 3), "duration_s": round(b - a, 3)} for s, a, b in window],
        }
    )
    if "expected_sequence" in cfg:
        result["details"]["expected_texts"] = [normalise(str(v), cfg) for v in cfg["expected_sequence"]]
    for event in capture.device_log:
        t_abs = capture.t_run_start + event["t"] / 1000.0 + float(cfg.get("read_after_event_s", 0.3))
        i = int(np.argmin([abs(t - t_abs) for t in times]))
        result["intent_vs_observed"].append(
            {"t_s": round(event["t"] / 1000.0, 3), "firmware_event": event["e"], "firmware_value": event["v"], "camera_saw": {"text": texts[i]}}
        )
    result["valid"] = True
    return result


def _text_images(measurement, record, verdict):
    images = measurement.get("_images") or {}
    plane = measurement.get("_plane")
    out = {}
    if measurement.get("valid"):
        segments = [{**s, "state": s["state"] or "off"} for s in measurement["details"].get("segments", [])]
        intents = [
            {"from_s": i["t_s"], "to_s": i["t_s"] + 0.3, "firmware_event": i["firmware_event"]} for i in measurement.get("intent_vs_observed", [])
        ]
        title = f"{verdict}  {record.get('contract', {}).get('id', '')}"
        out["timeline.png"] = draw.state_timeline(title, verdict, intents, segments, color_of=draw.labelled_states)
    if "last" in images and plane is not None and measurement.get("_region"):
        text = f"{verdict}  read: {measurement.get('details', {}).get('final_text', '')}"
        out["overlay.png"] = draw.plane_overlay(images["last"], plane, verdict, text, boxes=[(tuple(measurement["_region"]), (0, 140, 255), "screen")])
    return out


def _measure_text(cfg, scene, capture):
    result = measure_display_text(cfg, scene, capture)
    result["_region"] = cfg["region"]
    return result


def _text_samples(measurement):
    samples = measurement.get("_samples") or []
    if not samples:
        return ["t_s", "text"], []
    t0 = samples[0][0]
    return ["t_s", "text"], [[f"{t - t0:.3f}", v] for t, v in samples]


def _text_observe(cfg, scene, plane, detections, images):
    try:
        ocr = tesseract()
    except OcrUnavailable as exc:
        return {"problems": [str(exc)]}
    binary = prepare(rectify(images[-1], plane, [float(v) for v in cfg["region"]], float(cfg.get("px_per_cm", 40))), cfg)
    return {"text": read_text(ocr, binary, cfg)}


register(
    MeasureType(
        name="display_text",
        summary="Text on an OLED / LCD screen read with OCR: texts in order, final text, blank time.",
        used_for="OLED and LCD screens, e-paper, menus and status screens",
        metrics=_text_metrics,
        measure=_measure_text,
        images=_text_images,
        samples=_text_samples,
        observe=_text_observe,
        summary_details=("observed_texts", "expected_texts", "final_text"),
    )
)
