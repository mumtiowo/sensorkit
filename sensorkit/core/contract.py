"""Test contracts: what the hardware must physically do, locked before testing.

A contract moves from ``draft`` to ``locked`` once, through developer approval.
Locking records a SHA-256 of the contract body in an append-only ledger and
makes the file read-only. Every test run re-hashes the contract and refuses to
run if the file no longer matches the ledger. Changing requirements means
creating a new version; old versions and their results stay untouched.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import time
from pathlib import Path
from typing import Any

from . import measurement
from .config import ConfigError, load_app, state_dir

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{2,47}$")
BODY_FIELDS = (
    "id",
    "version",
    "app",
    "title",
    "description",
    "run",
    "scene",
    "measurement",
    "requirements",
    "supersedes",
    "created_at",
)


class ContractError(Exception):
    pass


class ContractTampered(ContractError):
    pass


def _contracts_dir(root: Path) -> Path:
    path = state_dir(root) / "contracts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _ledger_path(root: Path) -> Path:
    return _contracts_dir(root) / "ledger.jsonl"


def contract_path(root: Path, contract_id: str, version: int) -> Path:
    _check_id(contract_id)
    return _contracts_dir(root) / contract_id / f"v{int(version)}.json"


def _check_id(contract_id: str) -> None:
    if not ID_PATTERN.match(contract_id or ""):
        raise ContractError(
            f"Invalid contract id {contract_id!r}: use 3-48 lowercase letters, digits and dashes"
        )


def body_of(contract: dict[str, Any]) -> dict[str, Any]:
    return {key: contract.get(key) for key in BODY_FIELDS}


def body_hash(contract: dict[str, Any]) -> str:
    canonical = json.dumps(body_of(contract), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def _ledger(root: Path) -> list[dict[str, Any]]:
    path = _ledger_path(root)
    if not path.exists():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(json.loads(line))
    return entries


def _ledger_lock(root: Path, contract_id: str, version: int) -> dict[str, Any] | None:
    for entry in _ledger(root):
        if entry.get("event") == "locked" and entry["id"] == contract_id and entry["version"] == version:
            return entry
    return None


def versions(root: Path, contract_id: str) -> list[int]:
    _check_id(contract_id)
    folder = _contracts_dir(root) / contract_id
    if not folder.exists():
        return []
    found = []
    for path in folder.glob("v*.json"):
        try:
            found.append(int(path.stem[1:]))
        except ValueError:
            continue
    return sorted(found)


def validate_requirements(measurement_cfg: dict[str, Any], requirements: list[dict[str, Any]]) -> None:
    if not requirements:
        raise ContractError("A contract needs at least one requirement")
    allowed = measurement.known_metrics(measurement_cfg)
    seen = set()
    for req in requirements:
        metric = req.get("metric")
        if metric not in allowed:
            raise ContractError(f"Unknown metric {metric!r}. Allowed for this app: {sorted(allowed)}")
        if metric in seen:
            raise ContractError(f"Metric {metric!r} appears twice")
        seen.add(metric)
        kinds = [k for k in ("expected", "min", "max", "equals") if k in req]
        if not kinds:
            raise ContractError(f"Requirement {metric!r} needs expected+tolerance, min/max, or equals")
        if "expected" in req:
            tol = req.get("tolerance")
            if not isinstance(tol, (int, float)) or tol <= 0:
                raise ContractError(f"Requirement {metric!r} needs a positive 'tolerance'")
            if not isinstance(req["expected"], (int, float)):
                raise ContractError(f"Requirement {metric!r}: 'expected' must be a number")
        if "min" in req and "max" in req and req["min"] > req["max"]:
            raise ContractError(f"Requirement {metric!r}: min is greater than max")
        if "equals" in req and not isinstance(req["equals"], bool):
            raise ContractError(f"Requirement {metric!r}: 'equals' must be true or false")


def create_draft(
    root: Path,
    *,
    app: str,
    contract_id: str,
    title: str,
    description: str,
    run: dict[str, Any],
    requirements: list[dict[str, Any]],
    measurement_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a draft, or replace the latest draft. Locked versions are never touched."""
    _check_id(contract_id)
    app_cfg = load_app(root, app)
    merged_measurement = dict(app_cfg["measurement"])
    for key, value in (measurement_overrides or {}).items():
        if key == "type":
            raise ContractError("The measurement type is defined by the app and cannot be overridden")
        merged_measurement[key] = value
    run_args = {
        "mode": int(run.get("mode", 0)),
        "a": int(run.get("a", 0)),
        "b": int(run.get("b", 0)),
        "c": int(run.get("c", 0)),
    }
    validate_requirements(merged_measurement, requirements)

    existing = versions(root, contract_id)
    supersedes = None
    if existing:
        latest = get(root, contract_id, existing[-1])
        if latest["app"] != app:
            raise ContractError(f"Contract {contract_id!r} belongs to app {latest['app']!r}")
        if latest["status"] == "draft":
            version = existing[-1]
            supersedes = latest.get("supersedes")
        else:
            version = existing[-1] + 1
            supersedes = existing[-1]
    else:
        version = 1

    contract = {
        "id": contract_id,
        "version": version,
        "app": app,
        "title": title,
        "description": description,
        "run": run_args,
        "scene": app_cfg["scene"],
        "measurement": merged_measurement,
        "requirements": requirements,
        "supersedes": supersedes,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "status": "draft",
        "lock": None,
    }
    _write(contract_path(root, contract_id, version), contract)
    return contract


def get(root: Path, contract_id: str, version: int | None = None) -> dict[str, Any]:
    found = versions(root, contract_id)
    if not found:
        raise ContractError(f"Contract {contract_id!r} does not exist")
    version = found[-1] if version is None else int(version)
    path = contract_path(root, contract_id, version)
    if not path.exists():
        raise ContractError(f"Contract {contract_id!r} has no version {version}")
    return _read(path)


def latest_locked(root: Path, contract_id: str) -> dict[str, Any]:
    for version in reversed(versions(root, contract_id)):
        contract = get(root, contract_id, version)
        if contract["status"] == "locked":
            return contract
    raise ContractError(f"Contract {contract_id!r} has no locked version. Ask the developer to approve it.")


def list_all(root: Path, app: str | None = None) -> list[dict[str, Any]]:
    out = []
    folder = _contracts_dir(root)
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
        for version in versions(root, sub.name):
            c = get(root, sub.name, version)
            if app and c["app"] != app:
                continue
            out.append(
                {
                    "id": c["id"],
                    "version": c["version"],
                    "app": c["app"],
                    "title": c["title"],
                    "status": c["status"],
                    "sha256": (c.get("lock") or {}).get("sha256"),
                }
            )
    return out


def lock(root: Path, contract_id: str, version: int, approved_by: str) -> dict[str, Any]:
    if not approved_by or not approved_by.strip():
        raise ContractError("approved_by is required: name the developer who approved this contract")
    contract = get(root, contract_id, version)
    if contract["status"] == "locked":
        verify(root, contract)
        return contract
    validate_requirements(contract["measurement"], contract["requirements"])
    digest = body_hash(contract)
    lock_info = {
        "sha256": digest,
        "locked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "approved_by": approved_by.strip(),
    }
    contract["status"] = "locked"
    contract["lock"] = lock_info
    path = contract_path(root, contract_id, version)
    _write(path, contract)
    os.chmod(path, stat.S_IREAD)
    with _ledger_path(root).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"event": "locked", "id": contract_id, "version": int(version), **lock_info}) + "\n")
    return contract


def verify(root: Path, contract: dict[str, Any]) -> str:
    """Raise ContractTampered unless the locked contract still matches the ledger."""
    if contract.get("status") != "locked":
        raise ContractError(f"Contract {contract.get('id')!r} v{contract.get('version')} is not locked")
    entry = _ledger_lock(root, contract["id"], contract["version"])
    if entry is None:
        raise ContractTampered("Contract claims to be locked but the ledger has no lock entry")
    digest = body_hash(contract)
    if digest != entry["sha256"] or (contract.get("lock") or {}).get("sha256") != entry["sha256"]:
        raise ContractTampered(
            f"Contract {contract['id']} v{contract['version']} was modified after locking "
            f"(ledger {entry['sha256'][:12]}, file {digest[:12]})"
        )
    return digest


def load_template(root: Path, app: str, template: str) -> dict[str, Any]:
    from .config import app_dir

    path = app_dir(root, app) / "contracts" / f"{template}.json"
    if not path.exists():
        raise ConfigError(f"No contract template {template!r} for {app}")
    return _read(path)
