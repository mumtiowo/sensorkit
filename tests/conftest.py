import shutil
import socket
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A scratch SensorKit workspace with its own apps copy and a free rig port."""
    port = free_port()
    for folder in ("apps", "examples"):
        shutil.copytree(REPO / folder, tmp_path / folder, ignore=shutil.ignore_patterns("sk_generated.h", "build"))
    rig = (REPO / "sensorkit.rig.json").read_text(encoding="utf-8").replace("8765", str(port))
    (tmp_path / "sensorkit.rig.json").write_text(rig, encoding="utf-8")
    monkeypatch.setenv("SENSORKIT_ROOT", str(tmp_path))
    monkeypatch.delenv("SENSORKIT_PROFILE", raising=False)
    (tmp_path / ".port").write_text(str(port))
    return tmp_path


def rig_port(root: Path) -> int:
    return int((root / ".port").read_text())
