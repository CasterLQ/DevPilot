from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from agno.db.base import SessionType
from agno.run.base import RunStatus
from agno.run.workflow import WorkflowRunOutput
from agno.session.workflow import WorkflowSession

from devpilot.auth.service import AuthService
from devpilot.config import Settings
from devpilot.contracts import TaskScope
from devpilot.observability import TraceSink


def seed_source(
    settings, *, user="alice", task_id="source-task", repository="test-org/demo", completed=True
):
    sink = TraceSink(settings.db_file)
    scope = TaskScope(
        user_id=user, project_id="default", session_id="source-session-" + task_id, task_id=task_id
    )
    sink.bind(scope)
    report = {
        "outcome": "completed" if completed else "insufficient_evidence",
        "task_completed": completed,
        "route": "repo_analysis",
        "repository_mode": "github",
        "repository": repository,
        "task_id": task_id,
        "project_id": "default",
        "review_rounds": 1,
        "issues": [
            {
                "title": "Retry policy missing",
                "recommendation": "Add bounded retries.",
                "evidence": ["knowledge:default:guide:v1"],
            }
        ],
        "evidence_catalog": {"knowledge:default:guide:v1": {"source": "guide.md"}},
        "documents": [],
        "commits": [],
    }
    run = WorkflowRunOutput(
        run_id=task_id,
        session_id=scope.session_id,
        user_id=user,
        status=RunStatus.completed,
        content=report,
    )
    sink.db.upsert_session(
        WorkflowSession(
            session_id=scope.session_id, user_id=user, workflow_id="devpilot-analysis", runs=[run]
        )
    )
    sink.db.upsert_run(run, session_id=scope.session_id, user_id=user)
    sink.finish(scope, report)
    return task_id


@pytest.fixture
def governed(tmp_path):
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "governance.db").as_posix(),
        vector_dir=tmp_path / "vectors",
        github_repository="test-org/demo",
    )
    auth = AuthService(settings.db_file)
    principals = {}
    for user, roles in (
        ("alice", ["developer"]),
        ("bob", ["approver"]),
        ("viewer", ["viewer"]),
        ("outsider", ["developer"]),
    ):
        auth.create_user(user)
        auth.set_roles(user, "default" if user != "outsider" else "other", roles)
        principals[user] = auth.authenticate(auth.issue_token(user, ttl_seconds=3 * 86400))
    seed_source(settings)
    return settings, auth, principals


def test_proposal_is_native_paused_and_idempotent_but_not_completed(governed):
    from devpilot.governance.approvals import ActionService

    settings, auth, p = governed
    service = ActionService(settings)
    first = service.propose(p["alice"], "source-task", "same-key")
    second = service.propose(p["alice"], "source-task", "same-key")
    assert first["action_id"] == second["action_id"]
    assert first["approval_status"] == "pending" and first["native_status"] == "PAUSED"
    assert first["task_completed"] is False
    assert first["operation_id"] in first["payload"]["body"]
    scope = service.sink.lookup("alice", "default", first["task_id"])
    result = service.sink.result(scope)
    assert result["status"] == "PAUSED" and result["content"] is None
    assert result["task_completed"] is False
    assert result["run_id"] != first["task_id"]
    assert not any(e["event_type"] == "task_completed" for e in result["events"])
    native = service.sink.db.get_session(
        result["session_id"], session_type=SessionType.WORKFLOW, user_id="alice"
    )
    assert len(native.runs) == 1 and native.runs[0].is_paused


def test_only_current_other_approver_can_decide_and_approval_is_not_execution(governed):
    from devpilot.auth.contracts import AuthorizationError
    from devpilot.governance.approvals import ActionService, ApprovalService

    settings, auth, p = governed
    action = ActionService(settings).propose(p["alice"], "source-task", "approve-key")
    approvals = ApprovalService(settings)
    auth.set_roles("alice", "default", ["developer", "approver"])
    with pytest.raises(AuthorizationError):
        approvals.decide(p["alice"], action["approval_id"], "approve", 1)
    with pytest.raises(AuthorizationError):
        approvals.decide(p["viewer"], action["approval_id"], "approve", 1)
    approved = approvals.decide(p["bob"], action["approval_id"], "approve", 1)
    assert approved["approval_status"] == "approved" and approved["execution_state"] == "ready"
    assert approved["task_completed"] is False and approved["native_status"] == "PAUSED"
    again = approvals.decide(p["bob"], action["approval_id"], "approve", 1)
    assert again["version"] == approved["version"]
    from devpilot.governance.contracts import ConflictError

    with pytest.raises(ConflictError):
        approvals.decide(p["bob"], action["approval_id"], "reject", approved["version"])
    auth.set_roles("bob", "default", [])
    with pytest.raises(AuthorizationError):
        approvals.revoke(p["bob"], action["approval_id"], approved["version"])


@pytest.mark.parametrize(
    "mutation", ["other_user", "incomplete", "wrong_repository", "unknown_evidence"]
)
def test_invalid_or_foreign_source_cannot_create_executable_action(governed, mutation):
    from devpilot.governance.approvals import ActionService

    settings, auth, p = governed
    if mutation == "other_user":
        seed_source(settings, user="viewer", task_id="bad")
    else:
        seed_source(
            settings,
            task_id="bad",
            completed=mutation != "incomplete",
            repository="other/repo" if mutation == "wrong_repository" else "test-org/demo",
        )
    if mutation == "unknown_evidence":
        sink = TraceSink(settings.db_file)
        session = sink.db.get_session(
            "source-session-bad", session_type=SessionType.WORKFLOW, user_id="alice"
        )
        run = session.runs[0]
        run.content["issues"][0]["evidence"] = ["invented"]
        sink.db.upsert_run(run, session_id=session.session_id, user_id="alice")
    with pytest.raises((LookupError, ValueError)):
        ActionService(settings).propose(p["alice"], "bad", "bad-key")


def test_native_decision_guard_gap_repairs_without_reviving_revocation(governed, monkeypatch):
    from devpilot.governance.approvals import ActionService, ApprovalService

    settings, auth, p = governed
    action = ActionService(settings).propose(p["alice"], "source-task", "gap")
    approvals = ApprovalService(settings)
    original = approvals._activate_guard
    monkeypatch.setattr(
        approvals,
        "_activate_guard",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("injected crash")),
    )
    with pytest.raises(RuntimeError):
        approvals.decide(p["bob"], action["approval_id"], "approve", 1)
    assert approvals.store.get_guard(action["approval_id"])["state"] == "pending"
    assert approvals.store.get_approval(action["approval_id"])["status"] == "approved"
    monkeypatch.setattr(approvals, "_activate_guard", original)
    repaired = approvals.repair(action["approval_id"])
    assert repaired["execution_state"] == "ready"
    revoked = approvals.revoke(p["alice"], action["approval_id"], repaired["version"])
    assert revoked["execution_state"] == "revoked"
    assert approvals.repair(action["approval_id"])["execution_state"] == "revoked"


def test_expired_approval_and_revoked_requester_do_not_become_ready(governed):
    from devpilot.governance.approvals import ActionService, ApprovalService
    from devpilot.governance.contracts import ConflictError

    settings, auth, p = governed
    action = ActionService(settings).propose(p["alice"], "source-task", "expiry")
    approvals = ApprovalService(settings, clock=lambda: action["expires_at"] + 1)
    with pytest.raises(ConflictError):
        approvals.decide(p["bob"], action["approval_id"], "approve", 1)
    assert approvals.store.get_guard(action["approval_id"])["state"] == "expired"
    action = ActionService(settings).propose(p["alice"], "source-task", "requester-disabled")
    auth.set_active("alice", False)
    with pytest.raises((ValueError, PermissionError)):
        ApprovalService(settings).decide(p["bob"], action["approval_id"], "approve", 1)


def test_concurrent_proposals_start_one_native_run_and_conflicting_decisions_have_one_winner(
    governed,
):
    from devpilot.governance.approvals import ActionService, ApprovalService
    from devpilot.governance.contracts import ConflictError

    settings, auth, p = governed
    barrier = Barrier(2)

    def propose(_):
        service = ActionService(settings)
        barrier.wait(timeout=10)
        return service.propose(p["alice"], "source-task", "concurrent")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(propose, range(2)))
    assert results[0]["action_id"] == results[1]["action_id"]
    service = ActionService(settings)
    action = service.view(p["alice"], results[0]["action_id"])
    assert action["native_status"] == "PAUSED"
    scope = service.scope(service.store.get_action(action["action_id"]))
    assert (
        len(
            service.sink.db.get_session(
                scope.session_id, session_type=SessionType.WORKFLOW, user_id="alice"
            ).runs
        )
        == 1
    )
    barrier = Barrier(2)

    def decide(decision):
        approvals = ApprovalService(settings)
        barrier.wait(timeout=10)
        try:
            return approvals.decide(p["bob"], action["approval_id"], decision, 1)["approval_status"]
        except ConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        decisions = list(pool.map(decide, ["approve", "reject"]))
    assert decisions.count("conflict") == 1
    assert set(decisions) & {"approved", "rejected"}


def test_revocation_guard_commits_before_native_mirror_and_repair_does_not_revive(
    governed, monkeypatch
):
    from devpilot.governance.approvals import ActionService, ApprovalService

    settings, auth, p = governed
    action = ActionService(settings).propose(p["alice"], "source-task", "revoke-gap")
    approvals = ApprovalService(settings)
    approved = approvals.decide(p["bob"], action["approval_id"], "approve", 1)
    original = approvals.sink.db.update_approval
    monkeypatch.setattr(
        approvals.sink.db,
        "update_approval",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("native mirror unavailable")),
    )
    with pytest.raises(RuntimeError):
        approvals.revoke(p["alice"], action["approval_id"], approved["version"])
    assert approvals.store.get_guard(action["approval_id"])["state"] == "revoked"
    assert approvals.store.get_approval(action["approval_id"])["status"] == "approved"
    monkeypatch.setattr(approvals.sink.db, "update_approval", original)
    assert approvals.repair(action["approval_id"])["execution_state"] == "revoked"
    assert approvals.store.get_approval(action["approval_id"])["status"] == "revoked"


def test_tampered_action_snapshot_cannot_be_approved(governed):
    from devpilot.governance.approvals import ActionService, ApprovalService
    from devpilot.governance.contracts import ConflictError

    settings, auth, p = governed
    service = ActionService(settings)
    action = service.propose(p["alice"], "source-task", "tamper")
    with service.store.connect(immediate=True) as conn:
        conn.execute(
            "UPDATE dp_actions SET content_hash='tampered' WHERE action_id=?",
            (action["action_id"],),
        )
    with pytest.raises(ConflictError):
        ApprovalService(settings).decide(p["bob"], action["approval_id"], "approve", 1)
    assert service.store.get_approval(action["approval_id"])["status"] == "pending"


def test_duplicate_proposal_during_initialization_returns_same_preview(governed, monkeypatch):
    from devpilot.governance.approvals import ActionService

    settings, _, p = governed
    first, second = ActionService(settings), ActionService(settings)
    entered, release = Event(), Event()
    bind = first.sink.bind

    def blocked_bind(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=10)
        return bind(*args, **kwargs)

    monkeypatch.setattr(first.sink, "bind", blocked_bind)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(first.propose, p["alice"], "source-task", "initializing")
        try:
            assert entered.wait(timeout=10)
            preview = second.propose(p["alice"], "source-task", "initializing")
            assert preview["native_init_state"] == "initializing"
            assert preview["native_status"] is None and preview["outcome"] is None
            assert preview["task_completed"] is False
        finally:
            release.set()
        completed = pending.result(timeout=20)
    assert preview["action_id"] == completed["action_id"]
    assert completed["native_status"] == "PAUSED"


def test_rejected_native_gap_repairs_even_after_approver_revoked(governed, monkeypatch):
    from devpilot.governance.approvals import ActionService, ApprovalService

    settings, auth, p = governed
    action = ActionService(settings).propose(p["alice"], "source-task", "rejected-gap")
    service = ApprovalService(settings)
    original = service.sink.db.update_approval

    def crash_after_native(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("crash after persisted rejection")

    monkeypatch.setattr(service.sink.db, "update_approval", crash_after_native)
    with pytest.raises(RuntimeError):
        service.decide(p["bob"], action["approval_id"], "reject", 1)
    assert service.store.get_guard(action["approval_id"])["state"] == "pending"
    auth.set_roles("bob", "default", [])
    repaired = ApprovalService(settings).repair(action["approval_id"])
    assert repaired["execution_state"] == "rejected" and repaired["outcome"] == "failed"
    service = ApprovalService(settings)
    again = service.repair(action["approval_id"])
    assert again["version"] == repaired["version"]
    result = service.sink.result(service.scope(service.store.get_action(action["action_id"])))
    assert result["status"] == "ERROR" and result["outcome"] == "failed"
    assert len([e for e in result["events"] if e["event_type"] == "task_failed"]) == 1


@pytest.mark.parametrize("terminal", ["rejected", "revoked", "expired"])
def test_terminal_preview_matches_task_failure(governed, terminal):
    from devpilot.governance.approvals import ActionService, ApprovalService
    from devpilot.governance.contracts import ConflictError

    settings, _, p = governed
    action = ActionService(settings).propose(p["alice"], "source-task", terminal)
    service = ApprovalService(settings)
    if terminal == "rejected":
        service.decide(p["bob"], action["approval_id"], "reject", 1)
    elif terminal == "revoked":
        service.revoke(p["alice"], action["approval_id"], 1)
    else:
        service = ApprovalService(settings, clock=lambda: action["expires_at"] + 1)
        with pytest.raises(ConflictError):
            service.decide(p["bob"], action["approval_id"], "approve", 1)
    preview = service.view(p["alice"], action["action_id"])
    assert preview["outcome"] == "failed" and preview["task_completed"] is False
    assert preview["reason_code"] == "approval_" + terminal


def test_initialization_failure_is_terminal_and_duplicate_does_not_restart(governed, monkeypatch):
    from devpilot.governance.approvals import ActionService

    settings, _, p = governed
    service = ActionService(settings)
    calls = []

    def fail(*args):
        calls.append(1)
        raise RuntimeError("native initialization failed")

    monkeypatch.setattr("devpilot.governance.approvals.build_publish_workflow", fail)
    with pytest.raises(RuntimeError):
        service.propose(p["alice"], "source-task", "init-failed")
    preview = service.propose(p["alice"], "source-task", "init-failed")
    assert calls == [1]
    assert preview["native_init_state"] == "failed" and preview["outcome"] == "failed"
    result = service.sink.result(service.scope(service.store.get_action(preview["action_id"])))
    assert result["status"] == "ERROR" and result["outcome"] == "failed"
    assert result["task_completed"] is False


def test_version_conflicts_and_changed_source_do_not_mutate_snapshot(governed):
    from devpilot.governance.approvals import ActionService, ApprovalService
    from devpilot.governance.contracts import ConflictError

    settings, _, p = governed
    service = ApprovalService(settings)
    action = service.propose(p["alice"], "source-task", "version-key")
    for operation in (
        lambda: service.decide(p["bob"], action["approval_id"], "approve", 2),
        lambda: service.revoke(p["alice"], action["approval_id"], 2),
    ):
        with pytest.raises(ConflictError):
            operation()
    session = service.sink.db.get_session(
        "source-session-source-task", session_type=SessionType.WORKFLOW, user_id="alice"
    )
    session.runs[0].content["issues"][0]["recommendation"] = "A changed recommendation."
    service.sink.db.upsert_run(session.runs[0], session_id=session.session_id, user_id="alice")
    with pytest.raises(ConflictError):
        ActionService(settings).propose(p["alice"], "source-task", "version-key")
    assert service.view(p["alice"], action["action_id"])["payload"] == action["payload"]
    approved = service.decide(p["bob"], action["approval_id"], "approve", 1)
    assert approved["payload"] == action["payload"]


@pytest.mark.parametrize("revoke", ["role", "credential", "user"])
def test_approved_gap_cannot_grant_authority_after_approver_revocation(
    governed, monkeypatch, revoke
):
    from devpilot.governance.approvals import ApprovalService

    settings, auth, p = governed
    service = ApprovalService(settings)
    action = service.propose(p["alice"], "source-task", "revoke-" + revoke)
    monkeypatch.setattr(
        service, "_activate_guard", lambda *args: (_ for _ in ()).throw(RuntimeError("crash"))
    )
    with pytest.raises(RuntimeError):
        service.decide(p["bob"], action["approval_id"], "approve", 1)
    if revoke == "role":
        auth.set_roles("bob", "default", [])
    elif revoke == "credential":
        auth.revoke_token(p["bob"].credential_id)
    else:
        auth.set_active("bob", False)
    from devpilot.auth.contracts import AuthenticationError, AuthorizationError

    with pytest.raises((AuthenticationError, AuthorizationError)):
        ApprovalService(settings).repair(action["approval_id"])
    assert service.store.get_guard(action["approval_id"])["state"] == "pending"
