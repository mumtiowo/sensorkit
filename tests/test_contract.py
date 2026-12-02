import json
import os
import stat

import pytest

from sensorkit.core import contract

REQS = [
    {"metric": "distance_cm", "expected": 100, "tolerance": 5},
    {"metric": "lateral_cm", "expected": 0, "tolerance": 4},
]


def draft(root, **kw):
    args = dict(app="phantom-getaway", contract_id="pg-test", title="t", description="d", run={"mode": 0, "a": 100}, requirements=REQS)
    args.update(kw)
    return contract.create_draft(root, **args)


def test_draft_lock_verify(workspace):
    c = draft(workspace)
    assert c["status"] == "draft" and c["version"] == 1
    with pytest.raises(contract.ContractError):
        contract.verify(workspace, c)
    locked = contract.lock(workspace, "pg-test", 1, "dev")
    assert locked["status"] == "locked"
    assert contract.verify(workspace, contract.get(workspace, "pg-test", 1)) == locked["lock"]["sha256"]
    path = contract.contract_path(workspace, "pg-test", 1)
    assert not os.access(path, os.W_OK), "locked contract file must be read-only"


def test_drafts_can_be_replaced_until_locked(workspace):
    draft(workspace, title="first")
    c = draft(workspace, title="second")
    assert c["version"] == 1 and contract.get(workspace, "pg-test")["title"] == "second"


def test_changing_a_locked_contract_creates_a_new_version(workspace):
    draft(workspace)
    contract.lock(workspace, "pg-test", 1, "dev")
    v2 = draft(workspace, requirements=[{"metric": "distance_cm", "expected": 100, "tolerance": 50}])
    assert v2["version"] == 2 and v2["supersedes"] == 1
    assert contract.get(workspace, "pg-test", 1)["requirements"] == REQS
    with pytest.raises(contract.ContractError):
        contract.verify(workspace, v2)  # drafts can never be tested
    assert contract.latest_locked(workspace, "pg-test")["version"] == 1


def test_tampering_is_detected(workspace):
    draft(workspace)
    contract.lock(workspace, "pg-test", 1, "dev")
    path = contract.contract_path(workspace, "pg-test", 1)
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    data = json.loads(path.read_text())
    data["requirements"][0]["tolerance"] = 50  # loosen the test after the fact
    path.write_text(json.dumps(data))
    with pytest.raises(contract.ContractTampered):
        contract.verify(workspace, contract.get(workspace, "pg-test", 1))


def test_forged_lock_without_ledger_is_rejected(workspace):
    c = draft(workspace)
    path = contract.contract_path(workspace, "pg-test", 1)
    c["status"] = "locked"
    c["lock"] = {"sha256": contract.body_hash(c), "locked_at": "x", "approved_by": "agent"}
    path.write_text(json.dumps(c))
    with pytest.raises(contract.ContractTampered):
        contract.verify(workspace, contract.get(workspace, "pg-test", 1))


@pytest.mark.parametrize(
    "reqs",
    [
        [],
        [{"metric": "not_a_metric", "expected": 1, "tolerance": 1}],
        [{"metric": "distance_cm", "expected": 100, "tolerance": 0}],
        [{"metric": "distance_cm"}],
        [{"metric": "distance_cm", "min": 5, "max": 1}],
    ],
)
def test_invalid_requirements_are_rejected(workspace, reqs):
    with pytest.raises(contract.ContractError):
        draft(workspace, requirements=reqs)


def test_approval_needs_a_name(workspace):
    draft(workspace)
    with pytest.raises(contract.ContractError):
        contract.lock(workspace, "pg-test", 1, "  ")


def test_measurement_type_cannot_be_overridden(workspace):
    with pytest.raises(contract.ContractError):
        draft(workspace, measurement_overrides={"type": "light_timing"})
