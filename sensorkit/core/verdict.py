"""PASS / FAIL / INCONCLUSIVE decisions.

The verdict is computed here, in Python, from camera measurements. The agent
that wrote the firmware never decides whether its own code passed.

For a numeric requirement with allowed range [lo, hi] and a measurement
``v`` with uncertainty ``u``:

* PASS          the whole interval [v-u, v+u] lies inside [lo, hi]
* FAIL          the whole interval lies outside [lo, hi]
* INCONCLUSIVE  the interval straddles a limit

Overall: FAIL if any requirement clearly fails; otherwise INCONCLUSIVE if any
requirement is inconclusive or the evidence is unreliable; otherwise PASS.
"""

from __future__ import annotations

import math
from typing import Any

PASS = "PASS"
FAIL = "FAIL"
INCONCLUSIVE = "INCONCLUSIVE"


def allowed_range(req: dict[str, Any]) -> tuple[float, float]:
    if "expected" in req:
        return req["expected"] - req["tolerance"], req["expected"] + req["tolerance"]
    return req.get("min", -math.inf), req.get("max", math.inf)


def check_requirement(req: dict[str, Any], metric: dict[str, Any] | None, evidence_valid: bool) -> dict[str, Any]:
    name = req["metric"]
    out: dict[str, Any] = {"metric": name, "requirement": _describe(req)}
    if metric is None or metric.get("value") is None:
        if evidence_valid:
            out.update(status=FAIL, measured=None, reason="The required behaviour was never observed by the camera.")
        else:
            out.update(status=INCONCLUSIVE, measured=None, reason="No reliable measurement.")
        return out

    value, u = metric["value"], float(metric.get("uncertainty", 0.0))
    out["measured"] = value
    out["uncertainty"] = u
    out["unit"] = metric.get("unit")

    if "equals" in req:
        ok = bool(value) == req["equals"]
        out.update(status=PASS if ok else FAIL, reason="" if ok else f"Expected {req['equals']}, observed {bool(value)}.")
        return out

    lo, hi = allowed_range(req)
    if value - u >= lo and value + u <= hi:
        out.update(status=PASS, reason="")
    elif value + u < lo or value - u > hi:
        side = "below" if value + u < lo else "above"
        out.update(status=FAIL, reason=f"Measured {value:g}±{u:g} is clearly {side} the allowed range [{lo:g}, {hi:g}].")
    else:
        out.update(
            status=INCONCLUSIVE,
            reason=f"Measured {value:g}±{u:g} overlaps a limit of [{lo:g}, {hi:g}]; the camera cannot confirm the result.",
        )
    if "expected" in req:
        out["error"] = round(value - req["expected"], 3)
    return out


def _describe(req: dict[str, Any]) -> str:
    if "expected" in req:
        return f"{req['expected']:g} ± {req['tolerance']:g}"
    if "equals" in req:
        return f"= {req['equals']}"
    lo, hi = allowed_range(req)
    parts = []
    if lo != -math.inf:
        parts.append(f">= {lo:g}")
    if hi != math.inf:
        parts.append(f"<= {hi:g}")
    return " and ".join(parts)


def evaluate(requirements: list[dict[str, Any]], measurement: dict[str, Any]) -> dict[str, Any]:
    valid = bool(measurement.get("valid"))
    checks = [check_requirement(req, measurement.get("metrics", {}).get(req["metric"]), valid) for req in requirements]
    statuses = [c["status"] for c in checks]
    if FAIL in statuses:
        verdict = FAIL
        summary = "At least one valid measurement clearly violates the requirements."
    elif INCONCLUSIVE in statuses or not valid:
        verdict = INCONCLUSIVE
        summary = "The evidence cannot confirm the result. " + " ".join(measurement.get("problems", []))
    else:
        verdict = PASS
        summary = "Every measurement, including its uncertainty, meets the requirements."
    return {"verdict": verdict, "summary": summary.strip(), "checks": checks}
