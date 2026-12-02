"""Camera input and ArUco-based plane mapping.

Frame sources
-------------
* ``"http://.../shot.jpg"``  snapshot URL (phone apps such as IP Webcam, or the virtual rig)
* ``0``, ``1`` ...           local webcam index (USB, DroidCam, Windows Phone Link)
* ``"rtsp://..."`` or any other URL OpenCV can open as a stream

Geometry
--------
Reference markers with known positions (in cm) define the floor plane. Their
detected centres give a homography from image pixels to centimetres. A marker
on the moving object is then located on that plane.
"""

from __future__ import annotations

import math
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

DICTIONARIES = {
    "DICT_4X4_50": cv2.aruco.DICT_4X4_50,
    "DICT_4X4_100": cv2.aruco.DICT_4X4_100,
    "DICT_5X5_50": cv2.aruco.DICT_5X5_50,
    "DICT_6X6_50": cv2.aruco.DICT_6X6_50,
}


class CameraError(Exception):
    pass


# ---------------------------------------------------------------- detection


class Detector:
    def __init__(self, dictionary: str = "DICT_4X4_50"):
        if dictionary not in DICTIONARIES:
            raise CameraError(f"Unsupported ArUco dictionary {dictionary!r}")
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        self._detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(DICTIONARIES[dictionary]), params)

    def detect(self, image: np.ndarray) -> dict[int, np.ndarray]:
        gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        corners, ids, _ = self._detector.detectMarkers(gray)
        found: dict[int, np.ndarray] = {}
        if ids is None:
            return found
        for marker_corners, marker_id in zip(corners, ids.flatten()):
            found[int(marker_id)] = marker_corners.reshape(4, 2).astype(np.float64)
        return found


def decode(jpeg: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise CameraError("Could not decode camera frame")
    return image


def encode(image: np.ndarray, quality: int = 85) -> bytes:
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise CameraError("Could not encode frame")
    return buf.tobytes()


# ---------------------------------------------------------------- geometry


@dataclass
class Plane:
    """Homography from image pixels to plane coordinates in cm."""

    H: np.ndarray
    H_inv: np.ndarray
    reference_size_error_cm: float
    camera_shift_px: float
    seen: dict[int, int] = field(default_factory=dict)

    def to_world(self, points: np.ndarray) -> np.ndarray:
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.H).reshape(-1, 2)

    def to_image(self, points: np.ndarray) -> np.ndarray:
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.H_inv).reshape(-1, 2)


def fit_plane(detections: list[dict[int, np.ndarray]], scene: dict[str, Any]) -> tuple[Plane | None, list[str]]:
    """Fit the image-to-plane homography from reference markers seen across frames."""
    refs = {int(k): np.asarray(v, dtype=np.float64) for k, v in scene["reference_markers"].items()}
    size_cm = float(scene.get("reference_marker_size_cm", 0) or 0)
    centers: dict[int, list[np.ndarray]] = {k: [] for k in refs}
    corners_seen: dict[int, np.ndarray] = {}
    for markers in detections:
        for marker_id in refs:
            if marker_id in markers:
                centers[marker_id].append(markers[marker_id].mean(axis=0))
                corners_seen.setdefault(marker_id, markers[marker_id])
    missing = [k for k, v in centers.items() if not v]
    if missing:
        return None, [f"Reference marker(s) {missing} not visible. Check lighting and that all corner markers are in view."]

    ids = sorted(refs)
    median = {k: np.median(np.array(centers[k]), axis=0) for k in ids}
    shift = max(float(np.max(np.linalg.norm(np.array(centers[k]) - median[k], axis=1))) for k in ids)
    img_pts = np.array([median[k] for k in ids])
    world_pts = np.array([refs[k] for k in ids])
    H, _ = cv2.findHomography(img_pts, world_pts, 0)
    if H is None:
        return None, ["Could not compute the floor plane from the reference markers (are they in a line?)"]
    plane = Plane(H=H, H_inv=np.linalg.inv(H), reference_size_error_cm=0.0, camera_shift_px=shift,
                  seen={k: len(centers[k]) for k in ids})
    if size_cm > 0:
        errors = []
        for marker_id, corners in corners_seen.items():
            world = plane.to_world(corners)
            sides = np.linalg.norm(world - np.roll(world, -1, axis=0), axis=1)
            errors.append(abs(float(np.mean(sides)) - size_cm))
        plane.reference_size_error_cm = max(errors) if errors else 0.0
    problems = []
    if shift > 6.0:
        problems.append(f"The camera moved during the run (reference markers shifted {shift:.1f} px).")
    return plane, problems


def marker_pose(corners_img: np.ndarray, plane: Plane) -> tuple[float, float, float]:
    """Return (x_cm, y_cm, heading_rad). Heading points from the marker's bottom edge to its top edge."""
    world = plane.to_world(corners_img)
    center = world.mean(axis=0)
    top = (world[0] + world[1]) / 2.0
    bottom = (world[2] + world[3]) / 2.0
    forward = top - bottom
    return float(center[0]), float(center[1]), math.atan2(float(forward[1]), float(forward[0]))


# ---------------------------------------------------------------- sources


class FrameSource:
    def read(self) -> tuple[float, bytes]:
        raise NotImplementedError

    def close(self) -> None:
        pass


class SnapshotSource(FrameSource):
    """Fetches one JPEG per request (IP Webcam's /shot.jpg, the virtual rig)."""

    def __init__(self, url: str, timeout: float = 3.0):
        self.url = url
        self.timeout = timeout

    def read(self) -> tuple[float, bytes]:
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(self.url, timeout=self.timeout) as resp:
                data = resp.read()
        except Exception as exc:  # noqa: BLE001 - report any network failure the same way
            raise CameraError(f"Camera snapshot failed ({self.url}): {exc}") from exc
        t1 = time.monotonic()
        return (t0 + t1) / 2.0, data


class StreamSource(FrameSource):
    """Continuously grabs from an OpenCV capture so reads always return the newest frame."""

    def __init__(self, spec: int | str):
        self.capture = cv2.VideoCapture(spec)
        if not self.capture.isOpened():
            raise CameraError(f"Could not open camera {spec!r}")
        self._lock = threading.Lock()
        self._latest: tuple[float, np.ndarray] | None = None
        self._last_returned = 0.0
        self._running = True
        self._thread = threading.Thread(target=self._grab, daemon=True)
        self._thread.start()

    def _grab(self) -> None:
        while self._running:
            ok, frame = self.capture.read()
            t = time.monotonic()
            if ok:
                with self._lock:
                    self._latest = (t, frame)
            else:
                time.sleep(0.01)

    def read(self) -> tuple[float, bytes]:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            with self._lock:
                latest = self._latest
            if latest and latest[0] > self._last_returned:
                self._last_returned = latest[0]
                return latest[0], encode(latest[1])
            time.sleep(0.005)
        raise CameraError("Camera stopped delivering frames")

    def close(self) -> None:
        self._running = False
        self._thread.join(timeout=1.0)
        self.capture.release()


def open_source(spec: int | str) -> FrameSource:
    if isinstance(spec, int) or (isinstance(spec, str) and spec.isdigit()):
        return StreamSource(int(spec))
    if isinstance(spec, str) and spec.startswith(("http://", "https://")) and spec.lower().split("?")[0].endswith(
        (".jpg", ".jpeg")
    ):
        return SnapshotSource(spec)
    return StreamSource(spec)


class Recorder:
    """Records timestamped frames from a source in a background thread."""

    def __init__(self, source: FrameSource, max_fps: float = 20.0):
        self.source = source
        self.min_interval = 1.0 / max_fps
        self.frames: list[tuple[float, bytes]] = []
        self.errors: list[str] = []
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while self._running:
            started = time.monotonic()
            try:
                self.frames.append(self.source.read())
            except CameraError as exc:
                self.errors.append(str(exc))
                time.sleep(0.2)
            remaining = self.min_interval - (time.monotonic() - started)
            if remaining > 0:
                time.sleep(remaining)

    def stop(self) -> list[tuple[float, bytes]]:
        self._running = False
        if self._thread:
            self._thread.join(timeout=5.0)
        return self.frames
