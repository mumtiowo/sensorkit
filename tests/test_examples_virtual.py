"""The catalogue demos in examples/ on the virtual rig: first draft FAILs, one config fix, same contract PASSes.

Virtual hardware only. Each virtual device has one physical difference from
what the first-draft firmware assumes, the same way phantom-getaway's virtual
car has a weaker right motor.
"""

from __future__ import annotations

import re

import pytest

from sensorkit.core import contract, firmware, runner
from sensorkit.core.config import load_rig, sketch_dir
from sensorkit.sim.rig import start_in_thread

CASES = [
    # app, template, define to fix, fixed value
    ("servo-sweep", "steps", {"SERVO_MIN_US": 500, "SERVO_MAX_US": 2500}),
    ("rgb-status", "self-test", {"SWAP_RED_GREEN": 1}),
    ("score-counter", "count-to-5", {"SEGMENT_PINS_REVERSED": 1}),
]


@pytest.fixture
def rig(workspace):
    server = start_in_thread(workspace)
    yield workspace
    server.shutdown()


def build_and_flash(root, app):
    build = firmware.compile_firmware(root, app, "virtual")
    assert build["ok"], build["output"]
    firmware.upload_firmware(root, app, "virtual", load_rig(root))


def set_defines(path, values):
    text = path.read_text(encoding="utf-8")
    for name, value in values.items():
        text, n = re.subn(rf"(#define\s+{name}\s+)\S+", rf"\g<1>{value}", text)
        assert n == 1, name
    path.write_text(text, encoding="utf-8")


@pytest.mark.e2e
@pytest.mark.parametrize("app,template,fix", CASES, ids=[c[0] for c in CASES])
def test_example_fail_fix_pass(rig, app, template, fix):
    root = rig
    tpl = contract.load_template(root, app, template)
    draft = contract.create_draft(
        root, app=app, contract_id=tpl["contract_id"], title=tpl["title"], description=tpl["description"],
        run=tpl["run"], requirements=tpl["requirements"],
    )
    contract.lock(root, draft["id"], draft["version"], approved_by="test")

    build_and_flash(root, app)
    first = runner.run_physical_test(root, draft["id"])
    assert first["verdict"] == "FAIL", first
    assert first["intent_vs_observed"], "the result must show what the firmware believed next to what the camera saw"

    set_defines(sketch_dir(root, app) / "app_config.h", fix)
    build_and_flash(root, app)
    second = runner.run_physical_test(root, draft["id"])
    assert second["verdict"] == "PASS", second
    assert second["firmware_hash"] != first["firmware_hash"]
    assert any(f.endswith("timeline.png") for f in second["evidence"])
