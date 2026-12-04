"""End-to-end rehearsal of the whole SensorKit loop on virtual hardware.

What runs for real:
  * the virtual rig process (virtual ESP32s + virtual phone camera),
  * the SensorKit MCP server over stdio, called exactly as Kiro calls it,
  * the apps' real app_logic.h compiled with g++,
  * ArUco detection, measurement, verdicts and evidence.

What is scripted: the agent's reasoning. Where Kiro would read the evidence and
edit firmware, this script applies the equivalent edit so the loop can run
unattended in CI. Everything runs in a scratch copy of the workspace.

Usage:  python scripts/virtual_e2e.py [--keep]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

REPO = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_workspace(dest: Path, port: int) -> Path:
    for folder in ("apps", "examples"):
        shutil.copytree(REPO / folder, dest / folder, ignore=shutil.ignore_patterns("sk_generated.h"))
    rig = (REPO / "sensorkit.rig.json").read_text(encoding="utf-8").replace("8765", str(port))
    (dest / "sensorkit.rig.json").write_text(rig, encoding="utf-8")
    return dest


def set_defines(path: Path, values: dict[str, object]) -> None:
    text = path.read_text(encoding="utf-8")
    for name, value in values.items():
        text, n = re.subn(rf"(#define\s+{name}\s+)\S+", rf"\g<1>{value}", text)
        if n != 1:
            raise RuntimeError(f"Could not set {name} in {path}")
    path.write_text(text, encoding="utf-8")


class Tools:
    def __init__(self, session: ClientSession, log):
        self.session = session
        self.log = log

    async def __call__(self, name: str, expect_error: bool = False, **arguments):
        result = await self.session.call_tool(name, arguments, read_timeout_seconds=300)
        data = result.structured_content
        if data is None:
            data = json.loads(result.content[0].text)
        data = data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data
        failed = result.is_error or (isinstance(data, dict) and data.get("ok") is False)
        if failed and not expect_error:
            raise RuntimeError(f"{name} failed: {data}")
        if failed:
            self.log(f"  {name} -> refused as expected: {data.get('error')}")
        return data


def describe(result: dict) -> str:
    parts = [f"{result.get('verdict')}"]
    for check in result.get("checks", []):
        measured = check.get("measured")
        shown = f"{measured:g}" if isinstance(measured, (int, float)) and not isinstance(measured, bool) else measured
        parts.append(f"{check['metric']}={shown} [{check['status']}]")
    return "  ".join(parts)


async def scenario(workspace: Path, port: int, log=print) -> dict:
    env = {"SENSORKIT_ROOT": str(workspace), "PYTHONPATH": str(REPO)}
    rig = subprocess.Popen(
        [sys.executable, "-m", "sensorkit", "sim"], cwd=REPO, env={**os.environ, **env},
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    outcomes: dict[str, object] = {}
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("virtual rig did not start: " + rig.stderr.read().decode(errors="replace"))

        params = StdioServerParameters(command=sys.executable, args=["-m", "sensorkit.mcp_server"], env=env, cwd=str(REPO))
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = Tools(session, log)
                names = sorted(t.name for t in (await session.list_tools()).tools)
                log(f"MCP tools: {', '.join(names)}")
                outcomes["tools"] = names

                # ------------------------------------------------ Phantom Getaway
                car_cfg = workspace / "apps/phantom-getaway/firmware/phantom_getaway/app_config.h"
                log("\n== Phantom Getaway ==")
                for template in ("drive-100", "drive-60"):
                    draft = (await tools("create_contract_from_template", app="phantom-getaway", template=template))["contract"]
                    locked = await tools("approve_contract", contract_id=draft["id"], version=draft["version"], approved_by="e2e developer")
                    log(f"contract {draft['id']} v{draft['version']} locked {locked['sha256'][:12]}")

                build = await tools("compile_firmware", app="phantom-getaway")
                log(f"compile first draft: ok={build['ok']} hash={build['firmware_hash']}")
                up = await tools("upload_firmware", app="phantom-getaway")
                log(f"upload: ok={up['ok']}")
                status = await tools("rig_status", app="phantom-getaway")
                log(f"rig_status ok={status['ok']} markers={status['camera'].get('markers_seen')} pose={status['camera'].get('object_pose')}")

                first = await tools("run_physical_test", contract_id="pg-drive-100")
                log(f"run 1 (first draft): {describe(first)}")
                outcomes["car_first"] = first["verdict"]
                for item in first.get("intent_vs_observed", []):
                    log(f"   firmware {item['firmware_event']} at {item['t_s']}s, camera saw {item['camera_saw']}")

                cal = await tools("calibrate_component", app="phantom-getaway", component="drive")
                log(f"calibration suggests {cal['suggested_config']} (predicted turn {cal['predicted_turn_rate_deg_s']} deg/s)")
                set_defines(car_cfg, cal["suggested_config"])
                log("agent step: applied calibration values to app_config.h")

                stale = await tools("run_physical_test", expect_error=True, contract_id="pg-drive-100")
                outcomes["stale_firmware_refused"] = stale.get("ok") is False
                log(f"run without uploading the fix is refused: {outcomes['stale_firmware_refused']}")

                await tools("compile_firmware", app="phantom-getaway")
                await tools("upload_firmware", app="phantom-getaway")
                second = await tools("run_physical_test", contract_id="pg-drive-100")
                log(f"run 2 (after fix): {describe(second)}")
                outcomes["car_fixed"] = second["verdict"]
                other = await tools("run_physical_test", contract_id="pg-drive-60")
                log(f"run 3 (60 cm, generalisation): {describe(other)}")
                outcomes["car_60"] = other["verdict"]

                # ------------------------------------------------ Haunted Crossing
                light_cfg = workspace / "apps/haunted-crossing/firmware/haunted_crossing/app_config.h"
                log("\n== Haunted Crossing ==")
                draft = (await tools("create_contract_from_template", app="haunted-crossing", template="one-cycle"))["contract"]
                await tools("approve_contract", contract_id=draft["id"], version=draft["version"], approved_by="e2e developer")
                await tools("compile_firmware", app="haunted-crossing")
                await tools("upload_firmware", app="haunted-crossing")
                first = await tools("run_physical_test", contract_id="hc-one-cycle")
                log(f"run 1 (first draft): {describe(first)}")
                outcomes["lights_first"] = first["verdict"]
                inverted = 0
                for item in first.get("intent_vs_observed", []):
                    log(f"   firmware {item['firmware_event']} {item['from_s']}-{item['to_s']}s, camera saw {item['camera_saw']}")
                    others = {"green", "yellow", "red"} - {item["firmware_event"].lower()}
                    inverted += set(item["camera_saw"].split("+")) == others
                if inverted >= 2:
                    set_defines(light_cfg, {"LED_ACTIVE_LOW": 1})
                    log("agent step: every phase shows the opposite LEDs -> module is active-low, set LED_ACTIVE_LOW 1")
                await tools("compile_firmware", app="haunted-crossing")
                await tools("upload_firmware", app="haunted-crossing")
                second = await tools("run_physical_test", contract_id="hc-one-cycle")
                log(f"run 2 (after fix): {describe(second)}")
                outcomes["lights_fixed"] = second["verdict"]
                outcomes["evidence_example"] = second.get("evidence")
    finally:
        rig.terminate()
        rig.wait(timeout=10)
    return outcomes


# A value may be one outcome, or a set of outcomes that all count as correct.
#
# car_fixed accepts INCONCLUSIVE as well as PASS, on purpose. pg-drive-100 allows
# +/- 4 cm of lateral drift, of which the camera's own uncertainty honestly claims
# about 1.5 cm, so a run only reports PASS when the car ends within ~2.5 cm of the
# line. One PWM step at the trimmed power is worth ~2.6 cm of drift over 100 cm,
# and calibration can only suggest whole PWM values, so a correctly fixed car
# still lands outside that band often enough to matter (measured: PASS 5/8; even
# at the ideal trim, PASS 13/14). INCONCLUSIVE means "the camera cannot confirm
# this", which is the right answer for a borderline measurement and is not a
# firmware failure. car_60 below is the stable proof that the fix generalises, so
# tighten that expectation rather than this one.
EXPECTED = {
    "car_first": "FAIL",
    "stale_firmware_refused": True,
    "car_fixed": {"PASS", "INCONCLUSIVE"},
    "car_60": "PASS",
    "lights_first": "FAIL",
    "lights_fixed": "PASS",
}


def meets(expected, got) -> bool:
    """Whether an observed outcome satisfies its entry in EXPECTED."""
    if isinstance(expected, (set, frozenset)):
        return got in expected
    return got == expected


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="keep the scratch workspace for inspection")
    args = parser.parse_args()
    workspace = Path(tempfile.mkdtemp(prefix="sensorkit-e2e-"))
    port = free_port()
    make_workspace(workspace, port)
    print(f"scratch workspace: {workspace}")
    started = time.monotonic()
    outcomes = asyncio.run(scenario(workspace, port))
    failed = {k: outcomes.get(k) for k, v in EXPECTED.items() if not meets(v, outcomes.get(k))}
    print(f"\nfinished in {time.monotonic() - started:.0f}s")
    print("RESULT:", "ALL EXPECTATIONS MET" if not failed else f"UNEXPECTED {failed}")
    if not args.keep:
        shutil.rmtree(workspace, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
