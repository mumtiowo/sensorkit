"""SensorKit MCP server: gives Kiro eyes and hands on physical hardware.

Kiro writes and fixes firmware. These tools let it compile and upload that
firmware, run a locked physical test, and read what the camera measured.
The PASS/FAIL verdict is computed by SensorKit, never by the agent.

Run with:  python -m sensorkit.mcp_server   (stdio transport)
"""

from __future__ import annotations

import logging
import sys
from functools import wraps
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from ..core import calibration, contract, evidence, firmware, runner
from ..core.camera import CameraError
from ..core.config import ConfigError, find_root, list_apps, load_app, load_rig
from ..core.device_link import DeviceError

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="[sensorkit] %(message)s")
log = logging.getLogger("sensorkit")

INSTRUCTIONS = """\
SensorKit runs firmware on real (or virtual) hardware and measures what physically happened with a camera.

Workflow:
1. rig_status(app) to confirm the device and camera are ready.
2. create_contract_from_template or create_contract to draft the physical requirements.
3. The developer approves the contract (approve_contract). Locked contracts cannot change; never edit .sensorkit/.
4. compile_firmware -> upload_firmware -> run_physical_test(contract_id).
5. On FAIL, read checks and intent_vs_observed, fix the firmware, then compile, upload and rerun the SAME contract.
6. For motor drift, calibrate_component gives measured values; apply them in app_config.h yourself.
On INCONCLUSIVE, fix the measurement setup, not the firmware. stop_test stops the hardware immediately.
"""

server = MCPServer(name="sensorkit", instructions=INSTRUCTIONS, version="0.1.0")
KNOWN_ERRORS = (
    ConfigError,
    contract.ContractError,
    firmware.FirmwareError,
    runner.RunError,
    calibration.CalibrationError,
    DeviceError,
    CameraError,
    FileNotFoundError,
    ValueError,
)


def _root():
    return find_root()


def _target(target: str | None) -> tuple[dict[str, Any], str]:
    rig = load_rig(_root())
    return rig, target or rig["target"]


def safe(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except KNOWN_ERRORS as exc:
            log.info("%s failed: %s", fn.__name__, exc)
            return {"ok": False, "error": str(exc), "error_type": type(exc).__name__}

    return wrapper


READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False)
PHYSICAL = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True)


@server.tool(annotations=READ_ONLY)
@safe
def rig_status(app: str) -> dict[str, Any]:
    """Check that an app's device and camera are ready: device reachable, firmware hash, markers visible."""
    root = _root()
    rig = load_rig(root)
    out: dict[str, Any] = {"ok": True, "app": app, "rig_profile": rig["name"], "target": rig["target"]}
    _, _, device = runner.device_for(root, app)
    try:
        info = device.info()
        out["device"] = {**info, "status": device.status()}
        out["device"]["runs_current_source"] = info.get("firmware_hash") == firmware.firmware_hash(
            firmware.sketch_dir(root, app)
        )
    except DeviceError as exc:
        out["ok"] = False
        out["device"] = {"error": str(exc)}
    try:
        out["camera"] = runner.observe(root, app)
        if out["camera"]["problems"]:
            out["ok"] = False
    except CameraError as exc:
        out["ok"] = False
        out["camera"] = {"error": str(exc)}
    return out


@server.tool(annotations=READ_ONLY)
@safe
def list_sensorkit_apps() -> dict[str, Any]:
    """List the hardware applications in this workspace with their measurement type and firmware files."""
    from ..core import measurement as measurements
    from ..core.config import app_dir

    root = _root()
    apps = []
    for name in list_apps(root):
        cfg = load_app(root, name)
        folder = app_dir(root, name)
        apps.append(
            {
                "name": name,
                "folder": folder.relative_to(root).as_posix(),
                "title": cfg.get("title"),
                "description": cfg.get("description"),
                "measurement": cfg["measurement"]["type"],
                "metrics": measurements.known_metrics(cfg["measurement"]),
                "firmware": cfg["firmware"],
                "templates": sorted(p.stem for p in (folder / "contracts").glob("*.json")),
                "calibrations": sorted((cfg.get("calibration") or {}).keys()),
            }
        )
    catalogue = [{"type": t.name, "measures": t.summary, "used_for": t.used_for} for t in measurements.all_types()]
    return {"ok": True, "apps": apps, "measurement_types": catalogue}


@server.tool()
@safe
def create_contract(
    app: str,
    contract_id: str,
    title: str,
    description: str,
    run: dict[str, int],
    requirements: list[dict[str, Any]],
    measurement_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Draft physical test requirements. A draft cannot be tested until the developer approves it.

    run: {"mode": 0, "a": <app argument>, "b": 0, "c": 0}
    requirements: list of {"metric", "expected", "tolerance"} or {"metric", "min"/"max"} or {"metric", "equals": true}.
    Creating a contract with the id of a locked one starts a new version; locked versions never change.
    """
    c = contract.create_draft(
        _root(), app=app, contract_id=contract_id, title=title, description=description,
        run=run, requirements=requirements, measurement_overrides=measurement_overrides,
    )
    return {"ok": True, "contract": c, "next_step": "Ask the developer to review and approve this contract."}


@server.tool()
@safe
def create_contract_from_template(app: str, template: str) -> dict[str, Any]:
    """Draft a contract from an app's template in apps/<app>/contracts/<template>.json."""
    root = _root()
    t = contract.load_template(root, app, template)
    c = contract.create_draft(
        root, app=app, contract_id=t["contract_id"], title=t["title"], description=t.get("description", ""),
        run=t["run"], requirements=t["requirements"], measurement_overrides=t.get("measurement_overrides"),
    )
    return {"ok": True, "contract": c, "next_step": "Ask the developer to review and approve this contract."}


@server.tool(annotations=READ_ONLY)
@safe
def list_contracts(app: str | None = None) -> dict[str, Any]:
    """List contracts and versions with their status (draft or locked)."""
    return {"ok": True, "contracts": contract.list_all(_root(), app)}


@server.tool(annotations=READ_ONLY)
@safe
def get_contract(contract_id: str, version: int | None = None) -> dict[str, Any]:
    """Read one contract (latest version by default)."""
    return {"ok": True, "contract": contract.get(_root(), contract_id, version)}


@server.tool()
@safe
def approve_contract(contract_id: str, version: int, approved_by: str) -> dict[str, Any]:
    """Lock a draft contract. Only call this after the developer explicitly approved these exact requirements.

    approved_by: the developer's name. Locking is permanent for this version.
    """
    root = _root()
    rig = load_rig(root)
    if rig.get("require_dashboard_approval"):
        return {
            "ok": False,
            "error": "This rig requires the developer to approve contracts in the dashboard or with: python -m sensorkit approve",
        }
    c = contract.lock(root, contract_id, version, approved_by)
    return {"ok": True, "id": c["id"], "version": c["version"], "sha256": c["lock"]["sha256"]}


@server.tool()
@safe
def compile_firmware(app: str, target: str | None = None) -> dict[str, Any]:
    """Compile the app firmware. target: 'virtual' (this PC) or 'esp32'. Defaults to the rig profile's target."""
    _, target = _target(target)
    return firmware.compile_firmware(_root(), app, target)


@server.tool(annotations=PHYSICAL)
@safe
def upload_firmware(app: str, target: str | None = None, port: str | None = None) -> dict[str, Any]:
    """Upload the last successful build to the device. Requires developer approval on real hardware."""
    rig, target = _target(target)
    return firmware.upload_firmware(_root(), app, target, rig, port)


@server.tool(annotations=PHYSICAL)
@safe
def run_physical_test(contract_id: str, version: int | None = None) -> dict[str, Any]:
    """Run a locked contract on the hardware while the camera records, and return SensorKit's verdict.

    The hardware moves. On real hardware the developer must place the object at the start and approve.
    Returns PASS, FAIL or INCONCLUSIVE with per-requirement checks and firmware-intent vs camera evidence.
    """
    return runner.run_physical_test(_root(), contract_id, version)


@server.tool(annotations=READ_ONLY)
@safe
def get_test_result(run_id: str) -> dict[str, Any]:
    """Read a stored run (test or calibration), including full measurements and evidence file paths."""
    record = evidence.load_run(_root(), run_id)
    if record.get("kind") == "test":
        return {"ok": True, **runner.summarize(record), "measurement": record.get("measurement")}
    return {"ok": True, **record}


@server.tool(annotations=READ_ONLY)
@safe
def list_test_results(contract_id: str | None = None, app: str | None = None, limit: int = 10) -> dict[str, Any]:
    """List recent runs, newest first."""
    return {"ok": True, "runs": evidence.list_runs(_root(), contract_id, app, limit)}


@server.tool(annotations=PHYSICAL)
@safe
def calibrate_component(app: str, component: str) -> dict[str, Any]:
    """Drive short calibration runs, measure them, and suggest corrected firmware values (e.g. motor PWM).

    The hardware moves. This is not a verdict; apply the values in code, then rerun the locked contract.
    """
    return calibration.calibrate_component(_root(), app, component)


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True))
@safe
def stop_test(app: str) -> dict[str, Any]:
    """Stop the hardware immediately (motors off, lights off)."""
    _, _, device = runner.device_for(_root(), app)
    return {"ok": True, **device.stop(), "status": device.status()}


@server.tool(annotations=READ_ONLY)
@safe
def observe_scene(app: str) -> dict[str, Any]:
    """Look through the camera without moving anything: visible markers, object position, light brightness."""
    return {"ok": True, **runner.observe(_root(), app)}


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
