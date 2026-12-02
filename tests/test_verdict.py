"""Verdict rules, including property-based tests of the uncertainty logic."""

from hypothesis import given
from hypothesis import strategies as st

from sensorkit.core.verdict import FAIL, INCONCLUSIVE, PASS, check_requirement, evaluate

finite = st.floats(min_value=-1e4, max_value=1e4, allow_nan=False, allow_infinity=False)
positive = st.floats(min_value=1e-3, max_value=1e3, allow_nan=False, allow_infinity=False)
non_negative = st.floats(min_value=0, max_value=1e3, allow_nan=False, allow_infinity=False)


def metric(value, u):
    return {"value": value, "uncertainty": u, "unit": "cm"}


def test_document_examples():
    reqs = [
        {"metric": "distance_cm", "expected": 100, "tolerance": 5},
        {"metric": "lateral_cm", "expected": 0, "tolerance": 4},
        {"metric": "heading_error_deg", "expected": 0, "tolerance": 8},
    ]
    failing = {"valid": True, "metrics": {"distance_cm": metric(87, 1), "lateral_cm": metric(12, 1), "heading_error_deg": metric(3, 2)}}
    assert evaluate(reqs, failing)["verdict"] == FAIL
    passing = {"valid": True, "metrics": {"distance_cm": metric(98.5, 1), "lateral_cm": metric(1.5, 1), "heading_error_deg": metric(2, 2)}}
    assert evaluate(reqs, passing)["verdict"] == PASS
    edge = {"valid": True, "metrics": {"distance_cm": metric(104.5, 1), "lateral_cm": metric(0, 1), "heading_error_deg": metric(0, 2)}}
    assert evaluate(reqs, edge)["verdict"] == INCONCLUSIVE


def test_unreliable_evidence_never_passes():
    reqs = [{"metric": "distance_cm", "expected": 100, "tolerance": 5}]
    assert evaluate(reqs, {"valid": False, "metrics": {"distance_cm": None}, "problems": ["marker lost"]})["verdict"] == INCONCLUSIVE


def test_behaviour_never_observed_is_a_failure():
    reqs = [{"metric": "green_s", "expected": 5, "tolerance": 0.3}]
    assert evaluate(reqs, {"valid": True, "metrics": {"green_s": None}})["verdict"] == FAIL


@given(expected=finite, tol=positive, value=finite, u=non_negative)
def test_pass_means_whole_interval_inside(expected, tol, value, u):
    req = {"metric": "m", "expected": expected, "tolerance": tol}
    status = check_requirement(req, metric(value, u), True)["status"]
    if status == PASS:
        assert expected - tol <= value - u and value + u <= expected + tol
    if status == FAIL:
        assert value + u < expected - tol or value - u > expected + tol


@given(expected=finite, tol=positive, value=finite, u=non_negative, extra=non_negative)
def test_more_uncertainty_never_flips_pass_and_fail(expected, tol, value, u, extra):
    """Worse measurements can only move a result towards INCONCLUSIVE, never to the opposite verdict."""
    req = {"metric": "m", "expected": expected, "tolerance": tol}
    tight = check_requirement(req, metric(value, u), True)["status"]
    loose = check_requirement(req, metric(value, u + extra), True)["status"]
    if tight == PASS:
        assert loose in (PASS, INCONCLUSIVE)
    if tight == FAIL:
        assert loose in (FAIL, INCONCLUSIVE)
    if tight == INCONCLUSIVE:
        assert loose == INCONCLUSIVE


@given(st.lists(st.sampled_from([PASS, FAIL, INCONCLUSIVE]), min_size=1, max_size=6))
def test_overall_verdict_combination(statuses):
    reqs, metrics = [], {}
    values = {PASS: 0.0, FAIL: 100.0, INCONCLUSIVE: 1.0}
    for i, s in enumerate(statuses):
        reqs.append({"metric": f"m{i}", "expected": 0, "tolerance": 1})
        metrics[f"m{i}"] = metric(values[s], 0.5)
    verdict = evaluate(reqs, {"valid": True, "metrics": metrics})["verdict"]
    expected = FAIL if FAIL in statuses else INCONCLUSIVE if INCONCLUSIVE in statuses else PASS
    assert verdict == expected
