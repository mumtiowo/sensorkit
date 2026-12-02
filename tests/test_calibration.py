import pytest

from sensorkit.core import calibration

START = {"x_cm": 15, "y_cm": 35, "heading_deg": 0}


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(calibration.time, "monotonic", fake.monotonic)
    monkeypatch.setattr(calibration.time, "sleep", fake.sleep)
    return fake


def test_waits_until_car_is_back_at_start(monkeypatch, workspace, clock):
    poses = iter([None, {"x_cm": 70, "y_cm": 30, "heading_deg": -30}] + [{"x_cm": 16, "y_cm": 35.5, "heading_deg": 2}] * 50)
    monkeypatch.setattr("sensorkit.core.runner.observe", lambda *a, **k: {"object_pose": next(poses)})
    calibration._wait_for_start(workspace, "phantom-getaway", None, START, 30)
    assert clock.t < 5


def test_gives_up_with_instructions(monkeypatch, workspace, clock):
    monkeypatch.setattr("sensorkit.core.runner.observe", lambda *a, **k: {"object_pose": {"x_cm": 90, "y_cm": 20, "heading_deg": 0}})
    with pytest.raises(calibration.CalibrationError, match="Put the car back"):
        calibration._wait_for_start(workspace, "phantom-getaway", None, START, 10)


def test_suggestion_equalises_wheels():
    drives = [
        {"pwm": 200, "left_cm_s": 45.0, "right_cm_s": 40.0, "lag_s": 0.1},
        {"pwm": 150, "left_cm_s": 31.0, "right_cm_s": 27.5, "lag_s": 0.1},
    ]
    s = calibration.suggest_drive(drives, 180, 13)
    assert s["suggested_config"]["LEFT_PWM"] < s["suggested_config"]["RIGHT_PWM"]
    assert abs(s["predicted_turn_rate_deg_s"]) < 1.0
