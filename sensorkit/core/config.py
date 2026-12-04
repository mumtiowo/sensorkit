"""Workspace, application and rig configuration."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

RIG_FILE = "sensorkit.rig.json"
APP_FILE = "sensorkit.app.json"
STATE_DIR = ".sensorkit"


class ConfigError(Exception):
    pass


def find_root(start: Path | None = None) -> Path:
    """Locate the SensorKit workspace (the folder that contains sensorkit.rig.json)."""
    env = os.environ.get("SENSORKIT_ROOT")
    if env:
        root = Path(env).resolve()
        if not (root / RIG_FILE).exists():
            raise ConfigError(f"SENSORKIT_ROOT={root} has no {RIG_FILE}")
        return root
    here = (start or Path.cwd()).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / RIG_FILE).exists():
            return candidate
    package_root = Path(__file__).resolve().parents[2]
    if (package_root / RIG_FILE).exists():
        return package_root
    raise ConfigError(f"No {RIG_FILE} found from {here} upwards. Set SENSORKIT_ROOT.")


def state_dir(root: Path) -> Path:
    path = root / STATE_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Missing file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {path}: {exc}") from exc


# Applications live in apps/. Small demos of the measurement catalogue live in
# examples/ and work exactly like apps; a name in apps/ wins if both exist.
APP_FOLDERS = ("apps", "examples")


def app_dir(root: Path, app: str) -> Path:
    if not app or "/" in app or "\\" in app or app.startswith("."):
        raise ConfigError(f"Invalid app name: {app!r}")
    for folder in APP_FOLDERS:
        candidate = root / folder / app
        if (candidate / APP_FILE).exists():
            return candidate
    return root / APP_FOLDERS[0] / app


def list_apps(root: Path, folders: tuple[str, ...] = APP_FOLDERS) -> list[str]:
    names: set[str] = set()
    for folder in folders:
        base = root / folder
        if base.exists():
            names.update(p.name for p in base.iterdir() if (p / APP_FILE).exists())
    return sorted(names)


def load_app(root: Path, app: str) -> dict[str, Any]:
    path = app_dir(root, app) / APP_FILE
    cfg = _read_json(path)
    if cfg.get("name") != app:
        raise ConfigError(f"{path}: 'name' must be {app!r}")
    for key in ("firmware", "scene", "measurement"):
        if key not in cfg:
            raise ConfigError(f"{path}: missing '{key}'")
    return cfg


def sketch_dir(root: Path, app: str, app_cfg: dict[str, Any] | None = None) -> Path:
    cfg = app_cfg or load_app(root, app)
    return (app_dir(root, app) / cfg["firmware"]["sketch"]).resolve()


def load_rig(root: Path, profile: str | None = None) -> dict[str, Any]:
    """Return the selected rig profile with its name under the 'name' key."""
    rig = _read_json(root / RIG_FILE)
    name = profile or os.environ.get("SENSORKIT_PROFILE") or rig.get("active_profile")
    profiles = rig.get("profiles", {})
    if name not in profiles:
        raise ConfigError(f"Rig profile {name!r} not found. Available: {sorted(profiles)}")
    selected = dict(profiles[name])
    selected["name"] = name
    selected.setdefault("target", "virtual")
    selected.setdefault("apps", {})
    return selected


def rig_app(rig: dict[str, Any], app: str) -> dict[str, Any]:
    entry = rig["apps"].get(app)
    if not entry:
        raise ConfigError(f"Rig profile {rig['name']!r} has no entry for app {app!r}")
    if "device_url" not in entry or "camera" not in entry:
        raise ConfigError(f"Rig entry for {app!r} needs 'device_url' and 'camera'")
    return entry
