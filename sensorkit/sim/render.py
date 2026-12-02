"""Renders what an overhead phone camera would see, with real ArUco markers.

The rendered JPEGs go through exactly the same detection pipeline as frames
from a real phone, so the virtual rig tests SensorKit's measurement code too.
"""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

from ..core.camera import DICTIONARIES

MARKER_PX = 120
QUIET_PX = 20  # one marker cell of white border on each side


class Renderer:
    def __init__(
        self,
        scene: dict[str, Any],
        world_bounds: tuple[float, float, float, float],
        image_size: tuple[int, int] = (960, 540),
        image_quad: list[tuple[float, float]] | None = None,
        noise_sigma: float = 3.0,
        seed: int = 1,
    ):
        self.scene = scene
        self.width, self.height = image_size
        xmin, ymin, xmax, ymax = world_bounds
        quad = image_quad or [(60, 520), (900, 520), (850, 30), (110, 30)]
        world = np.float32([[xmin, ymin], [xmax, ymin], [xmax, ymax], [xmin, ymax]])
        self.H = cv2.getPerspectiveTransform(world, np.float32(quad))
        self.dictionary = cv2.aruco.getPredefinedDictionary(DICTIONARIES[scene.get("dictionary", "DICT_4X4_50")])
        self._patches: dict[int, np.ndarray] = {}
        rng = np.random.default_rng(seed)
        self._noise = [rng.normal(0, noise_sigma, (self.height, self.width, 1)).astype(np.int16) for _ in range(6)]
        self._frame = 0
        self.background = np.zeros((self.height, self.width, 3), np.uint8)

    # -------------------------------------------------- geometry helpers
    def to_image(self, points) -> np.ndarray:
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.H).reshape(-1, 2)

    def poly(self, img, world_pts, color, thickness=-1):
        pts = self.to_image(world_pts).astype(np.int32)
        if thickness < 0:
            cv2.fillPoly(img, [pts], color, cv2.LINE_AA)
        else:
            cv2.polylines(img, [pts], True, color, thickness, cv2.LINE_AA)

    def rect(self, img, cx, cy, length, width, theta, color, thickness=-1):
        f = np.array([math.cos(theta), math.sin(theta)])
        l = np.array([-math.sin(theta), math.cos(theta)])
        c = np.array([cx, cy])
        hl, hw = length / 2, width / 2
        corners = [c + f * hl + l * hw, c + f * hl - l * hw, c - f * hl - l * hw, c - f * hl + l * hw]
        self.poly(img, corners, color, thickness)

    def circle_points(self, cx, cy, r, n=40):
        a = np.linspace(0, 2 * math.pi, n, endpoint=False)
        return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], axis=1)

    def text(self, img, s, world_xy, scale=0.7, color=(200, 200, 200), thickness=2):
        p = self.to_image([world_xy])[0].astype(int)
        cv2.putText(img, s, tuple(p), cv2.FONT_HERSHEY_DUPLEX, scale, color, thickness, cv2.LINE_AA)

    # -------------------------------------------------- markers
    def _patch(self, marker_id: int) -> np.ndarray:
        if marker_id not in self._patches:
            marker = cv2.aruco.generateImageMarker(self.dictionary, marker_id, MARKER_PX, borderBits=1)
            patch = np.full((MARKER_PX + 2 * QUIET_PX, MARKER_PX + 2 * QUIET_PX), 255, np.uint8)
            patch[QUIET_PX:QUIET_PX + MARKER_PX, QUIET_PX:QUIET_PX + MARKER_PX] = marker
            self._patches[marker_id] = cv2.cvtColor(patch, cv2.COLOR_GRAY2BGR)
        return self._patches[marker_id]

    def draw_marker(self, img: np.ndarray, marker_id: int, cx: float, cy: float, theta: float, size_cm: float) -> None:
        """Draw a marker whose top edge faces `theta` (radians, 0 = +x)."""
        patch = self._patch(marker_id)
        p = patch.shape[0]
        half = size_cm * p / MARKER_PX / 2.0
        f = np.array([math.cos(theta), math.sin(theta)])
        l = np.array([-math.sin(theta), math.cos(theta)])
        c = np.array([cx, cy])
        world = [c + f * half + l * half, c + f * half - l * half, c - f * half - l * half, c - f * half + l * half]
        dst = self.to_image(world)
        x0, y0 = np.floor(dst.min(axis=0)).astype(int)
        x1, y1 = np.ceil(dst.max(axis=0)).astype(int)
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, self.width), min(y1, self.height)
        if x1 <= x0 or y1 <= y0:
            return
        src = np.float32([[0, 0], [p, 0], [p, p], [0, p]])
        M = cv2.getPerspectiveTransform(src, np.float32(dst - [x0, y0]))
        size = (x1 - x0, y1 - y0)
        warped = cv2.warpPerspective(patch, M, size, flags=cv2.INTER_LINEAR)
        mask = cv2.warpPerspective(np.full((p, p), 255, np.uint8), M, size, flags=cv2.INTER_LINEAR)
        roi = img[y0:y1, x0:x1]
        alpha = (mask.astype(np.float32) / 255.0)[..., None]
        roi[:] = (warped * alpha + roi * (1 - alpha)).astype(np.uint8)

    def draw_reference_markers(self, img: np.ndarray) -> None:
        size = float(self.scene.get("reference_marker_size_cm", 10))
        for marker_id, (x, y) in self.scene["reference_markers"].items():
            self.draw_marker(img, int(marker_id), float(x), float(y), math.pi / 2, size)

    def floor(self, base=(34, 26, 38)) -> np.ndarray:
        rng = np.random.default_rng(3)
        img = np.full((self.height, self.width, 3), base, np.uint8)
        grain = rng.normal(0, 6, (self.height // 4, self.width // 4, 1)).astype(np.float32)
        grain = cv2.resize(grain, (self.width, self.height), interpolation=cv2.INTER_CUBIC)[..., None]
        vignette = np.linspace(-1, 1, self.width)[None, :] ** 2 + np.linspace(-1, 1, self.height)[:, None] ** 2
        img = img.astype(np.float32) + grain - (vignette[..., None] * 10)
        return np.clip(img, 0, 255).astype(np.uint8)

    def finish(self, img: np.ndarray) -> bytes:
        self._frame += 1
        noisy = img.astype(np.int16) + self._noise[self._frame % len(self._noise)]
        out = np.clip(noisy, 0, 255).astype(np.uint8)
        out = cv2.GaussianBlur(out, (3, 3), 0)
        ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return buf.tobytes()


class CarRenderer(Renderer):
    def __init__(self, scene, marker_id: int, marker_size_cm: float, garage: tuple[float, float, float, float], start: tuple[float, float], **kw):
        super().__init__(scene, world_bounds=(-10, -10, 140, 80), **kw)
        self.marker_id = marker_id
        self.marker_size = marker_size_cm
        bg = self.floor()
        self.poly(bg, [(2, 2), (128, 2), (128, 68), (2, 68)], (70, 55, 80), 2)
        gx, gy, gw, gh = garage
        self.poly(bg, [(gx - gw / 2, gy - gh / 2), (gx + gw / 2, gy - gh / 2), (gx + gw / 2, gy + gh / 2), (gx - gw / 2, gy + gh / 2)], (0, 140, 255), 2)
        self.text(bg, "GARAGE", (gx - gw / 2 + 2, gy + gh / 2 + 3), 0.5, (0, 140, 255), 1)
        sx, sy = start
        self.poly(bg, [(sx - 1, sy - 12), (sx + 1, sy - 12), (sx + 1, sy + 12), (sx - 1, sy + 12)], (180, 170, 190))
        self.text(bg, "START", (sx - 8, sy - 15), 0.45, (180, 170, 190), 1)
        self.text(bg, "PHANTOM GETAWAY", (38, 76), 0.8, (150, 90, 200), 2)
        self.draw_reference_markers(bg)
        self.background = bg

    def frame(self, pose: tuple[float, float, float]) -> bytes:
        img = self.background.copy()
        x, y, th = pose
        f = np.array([math.cos(th), math.sin(th)])
        l = np.array([-math.sin(th), math.cos(th)])
        for side in (1, -1):
            for along in (5.5, -5.5):
                c = np.array([x, y]) + f * along + l * side * 7.8
                self.rect(img, c[0], c[1], 6.0, 2.6, th, (15, 15, 15))
        self.rect(img, x, y, 20.0, 14.0, th, (90, 40, 110))
        self.rect(img, x, y, 20.0, 14.0, th, (150, 80, 190), 1)
        self.draw_marker(img, self.marker_id, x, y, th, self.marker_size)
        return self.finish(img)


class LightRenderer(Renderer):
    COLORS_ON = {"red": (40, 40, 255), "yellow": (30, 220, 255), "green": (80, 255, 80)}
    COLORS_OFF = {"red": (30, 25, 70), "yellow": (25, 60, 75), "green": (30, 65, 30)}
    # A scene may name a light anything; render unknown names as plain white.
    DEFAULT_ON = (235, 235, 235)
    DEFAULT_OFF = (60, 60, 60)

    def __init__(self, scene, lights: dict[str, Any], **kw):
        kw.setdefault("image_quad", [(270, 525), (690, 525), (660, 20), (300, 20)])
        super().__init__(scene, world_bounds=(-6, -6, 46, 56), **kw)
        self.lights = lights
        bg = self.floor((28, 22, 30))
        self.poly(bg, [(11, 3), (29, 3), (29, 47), (11, 47)], (18, 18, 18))
        self.poly(bg, [(11, 3), (29, 3), (29, 47), (11, 47)], (70, 70, 70), 2)
        self.poly(bg, [(18, -6), (22, -6), (22, 3), (18, 3)], (40, 40, 40))
        self.text(bg, "HAUNTED", (31, 30), 0.55, (150, 90, 200), 1)
        self.text(bg, "CROSSING", (31, 26), 0.55, (150, 90, 200), 1)
        self.draw_reference_markers(bg)
        self.background = bg

    def frame(self, lit: dict[str, bool]) -> bytes:
        img = self.background.copy()
        glow = np.zeros_like(img)
        for name, spec in self.lights.items():
            cx, cy = spec["center"]
            r = float(spec.get("render_radius_cm", 4.5))
            on = lit.get(name, False)
            lit_color = self.COLORS_ON.get(name, self.DEFAULT_ON)
            self.poly(img, self.circle_points(cx, cy, r),
                      lit_color if on else self.COLORS_OFF.get(name, self.DEFAULT_OFF))
            if on:
                self.poly(glow, self.circle_points(cx, cy, r * 1.6), lit_color)
        if glow.any():
            small = cv2.resize(glow, (self.width // 4, self.height // 4), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (0, 0), 2.5)
            glow = cv2.resize(small, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
            img = cv2.addWeighted(img, 1.0, glow, 0.6, 0)
        return self.finish(img)
