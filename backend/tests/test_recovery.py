"""Durable scan and terminal-state behavior for governed publish tasks."""

import pytest
from test_approvals import governed as governed

from devpilot.governance.approvals import ApprovalService
from devpilot.governance.execution import ExecutionStore, ServiceActor
from devpilot.governance.recovery import RecoveryService


@pytest.mark.parametrize("decision", ["reject", "revoke"])
def test_scan_stops_native_run_after_terminal_approval(governed, decision):
    settings, _, principals = governed
    approvals = ApprovalService(settings)
    action = approvals.propose(principals["alice"], "source-task", decision)
    if decision == "reject":
        approvals.decide(principals["bob"], action["approval_id"], "reject", 1)
    else:
        approvals.revoke(principals["alice"], action["approval_id"], 1)
    service = RecoveryService(settings)
    result = service.recover_pending(ServiceActor("terminal-scan"))
    assert len(result) == 1
    assert result[0]["status"] == "ERROR"
    assert result[0]["native_status"] == "CANCELLED"
    assert service.recover_pending(ServiceActor("second-scan")) == []
    assert service.execution.operation(action["operation_id"])["state"] == "prepared"


def test_scan_expires_waiting_approval_without_dispatch(governed):
    settings, _, principals = governed
    action = ApprovalService(settings).propose(principals["alice"], "source-task", "expiry-scan")
    service = RecoveryService(settings, clock=lambda: action["expires_at"] + 1)
    result = service.recover_pending(ServiceActor("expiry-scan"))
    assert len(result) == 1
    assert result[0]["status"] == "ERROR"
    assert result[0]["reason_code"] == "approval_expired"
    assert result[0]["native_status"] == "CANCELLED"
    assert service.execution.get_guard(action["approval_id"])["state"] == "expired"
    assert service.execution.operation(action["operation_id"])["state"] == "prepared"


def test_scan_closes_pending_request_after_role_revocation(governed):
    settings, auth, principals = governed
    action = ApprovalService(settings).propose(principals["alice"], "source-task", "role-scan")
    auth.set_roles("alice", "default", [])
    service = RecoveryService(settings, writer=lambda *args: None)
    result = service.recover_pending(ServiceActor("role-scan"))
    assert len(result) == 1
    assert result[0]["status"] == "ERROR"
    assert result[0]["reason_code"] == "requester_not_authorized"
    assert result[0]["native_status"] == "CANCELLED"
    assert service.execution.operation(action["operation_id"])["state"] == "prepared"


def test_post_dispatch_role_change_cannot_erase_remote_success(governed):
    settings, auth, principals = governed
    approvals = ApprovalService(settings)
    action = approvals.propose(principals["alice"], "source-task", "late-role")
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    store = ExecutionStore(settings.db_file)
    actor = ServiceActor("first-worker")
    claim = store.claim(actor, action["task_id"])
    permit = store.issue_permit(actor, action["action_id"], claim, "test-org/demo")
    store.consume(action["action_id"], permit, "test-org/demo")
    store.release(actor, action["task_id"], claim)
    auth.set_roles("bob", "default", [])

    async def reconcile(settings, repository, name, arguments):
        assert name == "reconcile_github_issue"
        store.record_result(
            action["operation_id"],
            "succeeded",
            number=73,
            url="https://github.com/test-org/demo/issues/73",
        )
        return {"state": "succeeded"}

    service = RecoveryService(settings, writer=reconcile)
    result = service.advance(ServiceActor("recovery-worker"), action["task_id"])
    assert result["status"] == "COMPLETED"
    assert result["task_completed"] is True
    assert result["native_status"] == "COMPLETED"


def test_unknown_reconciliation_is_not_retried_by_scan(governed):
    settings, _, principals = governed
    approvals = ApprovalService(settings)
    action = approvals.propose(principals["alice"], "source-task", "unknown-scan")
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    store = ExecutionStore(settings.db_file)
    actor = ServiceActor("first-worker")
    claim = store.claim(actor, action["task_id"])
    permit = store.issue_permit(actor, action["action_id"], claim, "test-org/demo")
    store.consume(action["action_id"], permit, "test-org/demo")
    store.release(actor, action["task_id"], claim)
    calls = []

    async def reconcile(settings, repository, name, arguments):
        calls.append(name)
        store.record_result(action["operation_id"], "unknown", error_code="not_found")
        return {"state": "unknown"}

    service = RecoveryService(settings, writer=reconcile)
    first = service.recover_pending(ServiceActor("unknown-worker"))
    assert len(first) == 1
    assert first[0]["status"] == "RECONCILIATION_REQUIRED"
    assert service.recover_pending(ServiceActor("unknown-worker")) == []
    assert calls == ["reconcile_github_issue"]


def test_scan_repairs_persisted_success_without_network(governed):
    settings, _, principals = governed
    approvals = ApprovalService(settings)
    action = approvals.propose(principals["alice"], "source-task", "persisted-success")
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    store = ExecutionStore(settings.db_file)
    actor = ServiceActor("old-worker")
    claim = store.claim(actor, action["task_id"])
    permit = store.issue_permit(actor, action["action_id"], claim, "test-org/demo")
    store.consume(action["action_id"], permit, "test-org/demo")
    store.record_result(
        action["operation_id"],
        "succeeded",
        number=41,
        url="https://github.com/test-org/demo/issues/41",
    )
    store.release(actor, action["task_id"], claim)
    service = RecoveryService(settings)
    result = service.recover_pending(ServiceActor("new-worker"))
    assert len(result) == 1
    assert result[0]["status"] == result[0]["native_status"] == "COMPLETED"
    assert result[0]["issue_number"] == 41


def test_native_approved_guard_pending_with_revoked_actor_ends_safely(governed, monkeypatch):
    settings, auth, principals = governed
    approvals = ApprovalService(settings)
    action = approvals.propose(principals["alice"], "source-task", "repair-revoked")

    def crash(*args):
        raise RuntimeError("interrupted after native approval")

    monkeypatch.setattr(approvals, "_activate_guard", crash)
    with pytest.raises(RuntimeError):
        approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    auth.set_roles("bob", "default", [])
    service = RecoveryService(settings)
    result = service.recover_pending(ServiceActor("repair-worker"))
    assert len(result) == 1
    assert result[0]["status"] == "ERROR"
    assert result[0]["native_status"] == "CANCELLED"
    assert result[0]["reason_code"] == "approval_repair_invalid"


def test_cancel_waits_for_existing_worker_claim_then_recovers(governed):
    settings, _, principals = governed
    service = RecoveryService(settings)
    action = service.propose(principals["alice"], "source-task", "cancel-claimed")
    actor = ServiceActor("existing-worker")
    claim = service.execution.claim(actor, action["task_id"])
    result = service.cancel(principals["alice"], action["task_id"])
    assert result["cancel_result"] == "cancel_requested"
    assert result["task"]["native_status"] == "PAUSED"
    service.execution.release(actor, action["task_id"], claim)
    recovered = service.recover_pending(ServiceActor("replacement-worker"))
    assert recovered[0]["status"] == recovered[0]["native_status"] == "CANCELLED"
