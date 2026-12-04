"""PostFileSave hook: compile an app's firmware for the virtual rig as soon as the agent saves it.

Gives the agent immediate compiler feedback, and reminds it that a successful
compile is not a passing test.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main() -> int:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw or "{}")
    except json.JSONDecodeError:
        event = {}
    text = json.dumps(event) if event else raw
    match = re.search(r"(?:apps|examples)[\\/]+([a-z0-9-]+)[\\/]+firmware", text)
    if not match:
        return 0
    app = match.group(1)
    from sensorkit.core.firmware import compile_firmware

    result = compile_firmware(ROOT, app, "virtual")
    if result["ok"]:
        print(
            f"SensorKit: {app} firmware compiles (hash {result['firmware_hash']}). "
            "Compiling is not testing: upload_firmware, then run_physical_test on the locked contract before claiming a fix."
        )
        return 0
    print(f"SensorKit: {app} firmware does not compile:\n{result['output']}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
