"""The whole loop on virtual hardware, through the real MCP server over stdio."""

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import virtual_e2e  # noqa: E402


@pytest.mark.e2e
def test_fail_fix_pass_on_virtual_rig(workspace):
    port = int((workspace / ".port").read_text())
    outcomes = asyncio.run(virtual_e2e.scenario(workspace, port, log=lambda *_: None))
    for key, expected in virtual_e2e.EXPECTED.items():
        assert virtual_e2e.meets(expected, outcomes.get(key)), f"{key}: {outcomes.get(key)}"
    assert "run_physical_test" in outcomes["tools"]
