import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "scripts" / "kiro_hooks" / "guard_protected.py"


def run(event, unlock=False):
    env = {k: v for k, v in os.environ.items() if k != "SENSORKIT_UNLOCK_CORE"}
    if unlock:
        env["SENSORKIT_UNLOCK_CORE"] = "1"
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event), capture_output=True, text=True, env=env)
    return proc.returncode, proc.stderr


def test_unlock_variable_allows_core_edits():
    event = {"tool_name": "str_replace", "tool_input": {"path": "sensorkit/core/verdict.py"}}
    assert run(event, unlock=True)[0] == 0


@pytest.mark.parametrize(
    "event",
    [
        {"tool_name": "fs_write", "tool_input": {"path": "C:\\Seonsorkit\\.sensorkit\\contracts\\pg-drive-100\\v1.json"}},
        {"tool_name": "str_replace", "tool_input": {"path": "sensorkit/core/verdict.py", "oldStr": "a", "newStr": "b"}},
        {"tool_name": "fs_write", "tool_input": {"path": "sensorkit.rig.json"}},
        {"tool_name": "execute_pwsh", "tool_input": {"command": "Set-Content .sensorkit/contracts/ledger.jsonl ''"}},
        {"tool_name": "execute_bash", "tool_input": {"command": "echo x > .sensorkit/runs/index.jsonl"}},
        {"tool_name": "delete_file", "tool_input": {"targetFile": ".sensorkit/contracts/ledger.jsonl", "explanation": "x"}},
        {"tool_name": "smart_relocate", "tool_input": {"sourcePath": "apps/x.h", "destinationPath": "sensorkit/core/x.h"}},
    ],
)
def test_blocks_writes_to_protected_files(event):
    code, err = run(event)
    assert code == 2 and "SensorKit blocked" in err


@pytest.mark.parametrize(
    "event",
    [
        {"tool_name": "str_replace", "tool_input": {"path": "apps/phantom-getaway/firmware/phantom_getaway/app_config.h"}},
        {"tool_name": "execute_pwsh", "tool_input": {"command": "Get-Content .sensorkit/runs/x/result.json"}},
        {"tool_name": "fs_write", "tool_input": {"path": "apps/haunted-crossing/contracts/new.json"}},
        {"tool_name": "read_file", "tool_input": {"path": ".sensorkit/runs/x/overlay.png"}},
        {"tool_name": "mcp_sensorkit_get_test_result", "tool_input": {"run_id": "x"}},
        # Docs may mention protected folders; only the target path is checked for file tools.
        {"tool_name": "fs_write", "tool_input": {"path": "docs/HANDOFF.md", "text": "Never edit .sensorkit/ or sensorkit/core/verdict.py"}},
        {"tool_name": "str_replace", "tool_input": {"path": "README.md", "oldStr": "a", "newStr": "see sensorkit.rig.json"}},
    ],
)
def test_allows_firmware_edits_and_reading_evidence(event):
    code, _ = run(event)
    assert code == 0
