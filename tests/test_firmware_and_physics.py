import json
import subprocess

import numpy as np

from sensorkit.core import firmware
from sensorkit.core.config import sketch_dir
from sensorkit.sim.physics import DriveParams, LightModule, simulate_drive


def run_harness(artifact, *args):
    out = subprocess.run([artifact, *map(str, args)], capture_output=True, text=True, check=True).stdout
    return [json.loads(line) for line in out.splitlines()]


def test_virtual_build_runs_the_real_app_logic(workspace):
    build = firmware.compile_firmware(workspace, "phantom-getaway", "virtual")
    assert build["ok"], build["output"]
    events = run_harness(build["artifact"], "run", 0, 100, 0, 0)
    logs = [e for e in events if e["type"] == "log"]
    assert [e["e"] for e in logs] == ["DRIVE_START", "ARRIVED"]
    assert logs[-1]["t"] == 2000  # 100 cm / CM_PER_SECOND 50
    assert run_harness(build["artifact"], "info")[0]["firmware_hash"] == build["firmware_hash"]
    assert any(e["type"] == "rejected" for e in run_harness(build["artifact"], "run", 0, 999, 0, 0))


def test_stop_cuts_the_motors(workspace):
    build = firmware.compile_firmware(workspace, "phantom-getaway", "virtual")
    events = run_harness(build["artifact"], "run", 0, 100, 0, 0, 500)
    assert events[-1]["t"] == 500
    assert [e["e"] for e in events if e["type"] == "log"][-1] == "STOPPED"
    assert {e["v"] for e in events if e["type"] == "out" and e["t"] == 500} == {0}


def test_firmware_hash_tracks_source_changes(workspace):
    sketch = sketch_dir(workspace, "haunted-crossing")
    before = firmware.firmware_hash(sketch)
    cfg = sketch / "app_config.h"
    cfg.write_text(cfg.read_text().replace("#define YELLOW_MS 2000", "#define YELLOW_MS 2100"))
    assert firmware.firmware_hash(sketch) != before


def test_upload_refuses_a_stale_build(workspace):
    firmware.compile_firmware(workspace, "haunted-crossing", "virtual")
    cfg = sketch_dir(workspace, "haunted-crossing") / "app_config.h"
    cfg.write_text(cfg.read_text() + "\n// edited\n")
    try:
        firmware.upload_firmware(workspace, "haunted-crossing", "virtual", {"name": "virtual", "sim_url": "http://127.0.0.1:9"})
    except firmware.FirmwareError as exc:
        assert "changed since the last build" in str(exc)
    else:
        raise AssertionError("upload of a stale build must be refused")


def drive(left, right, ms=2000):
    events = [{"type": "out", "t": 0, "ch": 0, "v": left}, {"type": "out", "t": 0, "ch": 1, "v": right},
              {"type": "out", "t": ms, "ch": 0, "v": 0}, {"type": "out", "t": ms, "ch": 1, "v": 0}]
    params = DriveParams(run_gain_noise=0, run_ratio_noise=0)
    return simulate_drive(events, (15, 35, 0), params, np.random.default_rng(0))


def test_virtual_car_drifts_right_with_equal_power_and_goes_straight_when_trimmed():
    equal = drive(180, 180)
    assert equal.y[-1] < 35 - 10 and equal.th[-1] < -0.3
    trimmed = drive(165, 180)
    assert abs(trimmed.y[-1] - 35) < 1.0 and abs(trimmed.th[-1]) < 0.02


def test_active_low_module_inverts_leds():
    assert LightModule(active_low=True).lit({0: 1, 1: 0, 2: 0}) == {"red": False, "yellow": True, "green": True}
    assert LightModule(active_low=False).lit({0: 1, 1: 0, 2: 0}) == {"red": True, "yellow": False, "green": False}
