"""Stop hook: if firmware changed since its last physical test, tell the agent before it reports success."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from sensorkit.core.config import list_apps, sketch_dir
    from sensorkit.core.firmware import firmware_hash

    index = ROOT / ".sensorkit" / "runs" / "index.jsonl"
    if not index.exists():
        return 0
    runs = [json.loads(line) for line in index.read_text(encoding="utf-8").splitlines() if line.strip()]
    notes = []
    for app in list_apps(ROOT):
        tests = [r for r in runs if r.get("app") == app and r.get("kind") == "test"]
        if not tests:
            continue
        current = firmware_hash(sketch_dir(ROOT, app))
        tested = {r.get("firmware_hash"): r.get("verdict") for r in tests}
        if current not in tested:
            notes.append(f"{app}: firmware {current} has not been physically tested yet.")
        elif tested[current] != "PASS":
            notes.append(f"{app}: the latest firmware {current} was tested with verdict {tested[current]}, not PASS.")
    if notes:
        reason = (
            "SensorKit evidence check: " + " ".join(notes)
            + " Before finishing, either run the locked contract, or tell the developer plainly that this firmware is untested."
        )
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
