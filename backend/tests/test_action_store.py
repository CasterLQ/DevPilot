import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from agno.db.sqlite import SqliteDb

from devpilot.contracts import TaskScope
from devpilot.governance.store import ConflictError, GovernanceStore, NotFoundError


def scope(user="alice", project="default", task="publish"):
    return TaskScope(
        user_id=user, project_id=project, task_id=f"{user}-{project}-{task}", session_id=f"s-{task}"
    )


SOURCE = {"task_id": "analysis", "run_id": "analysis-run", "report_hash": "report-hash"}
PAYLOAD = {
    "repository": "example/project",
    "title": "Synthetic finding",
    "body": "Evidence-backed proposal.",
    "evidence": ["repo:README.md#L1"],
    "risk": "Requires review",
}


def create(store, **kwargs):
    return store.create_action(
        kwargs.pop("scope", scope()),
        kwargs.pop("source", SOURCE),
        kwargs.pop("payload", PAYLOAD),
        kwargs.pop("request_key", "request-1"),
        kwargs.pop("expires_at", 200),
        **kwargs,
    )


def test_action_snapshot_is_immutable_and_operation_marker_is_hashed(tmp_path):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    original = json.loads(json.dumps(PAYLOAD))
    action = create(store, payload=original)
    original["title"] = "mutated caller object"
    action["payload"]["title"] = "mutated returned object"
    saved = store.get_action(action["id"])
    assert saved["id"] == saved["action_id"]
    assert saved["version"] == 1
    assert saved["payload"]["title"] == "Synthetic finding"
    assert saved["payload"]["body"] == (
        f"Evidence-backed proposal.\n\n<!-- devpilot-operation:{saved['operation_id']} -->"
    )
    canonical = json.dumps(
        saved["payload"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    assert saved["content_hash"] == hashlib.sha256(canonical.encode()).hexdigest()
    assert saved["source_task_id"] == "analysis"
    assert saved["source_run_id"] == "analysis-run"
    assert saved["source_report_hash"] == "report-hash"
    assert saved["expires_at"] == 200 and saved["created_at"] == 100
    guard = store.get_guard(saved["approval_id"])
    assert guard["action_hash"] == saved["content_hash"]
    assert guard["action_version"] == 1 and guard["version"] == 1
    assert guard["state"] == "pending" and guard["approver_id"] is None
    with store.connect() as conn:
        operation = conn.execute("SELECT * FROM dp_operations").fetchone()
        assert operation["state"] == "prepared"
        assert operation["operation_id"] == saved["operation_id"]


def test_same_key_same_request_reuses_original_scope_snapshot_and_expiry(tmp_path):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    action = create(store)
    repeated = create(store, scope=scope(task="another-generated-task"), expires_at=300)
    assert repeated == action


@pytest.mark.parametrize(
    "change",
    [{"payload": dict(PAYLOAD, title="Different")}, {"source": dict(SOURCE, run_id="new-run")}],
)
def test_same_key_different_request_conflicts(tmp_path, change):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    create(store)
    with pytest.raises(ConflictError):
        create(store, **change)


def test_same_key_is_separate_for_each_owner_and_project(tmp_path):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    actions = [create(store, scope=s) for s in (scope(), scope("bob"), scope(project="other"))]
    assert len({a["id"] for a in actions}) == 3
    assert len(store.list_actions("default")) == 2
    assert [a["user_id"] for a in store.list_actions("default", owner_id="bob")] == ["bob"]


def test_concurrent_same_request_atomically_creates_one_complete_action(tmp_path):
    path = tmp_path / "db.sqlite"
    GovernanceStore(path, clock=lambda: 100)
    with ThreadPoolExecutor(max_workers=6) as workers:
        actions = list(
            workers.map(lambda _: create(GovernanceStore(path, clock=lambda: 100)), range(12))
        )
    assert len({a["id"] for a in actions}) == 1
    with sqlite3.connect(path) as conn:
        for table in ("dp_actions", "dp_action_guards", "dp_operations"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1


@pytest.mark.parametrize("expires_at", [100, 99, float("inf"), float("nan")])
def test_new_action_rejects_invalid_or_elapsed_expiry(tmp_path, expires_at):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    with pytest.raises(ValueError):
        create(store, expires_at=expires_at)
    assert store.list_actions("default") == []


def test_legacy_tasks_backfill_without_changing_old_rows_or_columns(tmp_path):
    path = tmp_path / "db.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE dp_tasks (task_id TEXT PRIMARY KEY,user_id TEXT NOT NULL,project_id TEXT NOT NULL,session_id TEXT NOT NULL,status TEXT NOT NULL,outcome TEXT,started_at REAL NOT NULL)"
        )
        conn.execute(
            "INSERT INTO dp_tasks VALUES ('old','alice','default','old-session','COMPLETED','completed',12)"
        )
        before_columns = conn.execute("PRAGMA table_info(dp_tasks)").fetchall()
        before_rows = conn.execute("SELECT * FROM dp_tasks").fetchall()
    store = GovernanceStore(path)
    binding = store.current_run("old")
    assert binding["task_id"] == binding["native_run_id"] == "old"
    assert binding["native_session_id"] == "old-session"
    assert binding["workflow_id"] == "devpilot-analysis" and binding["attempt_no"] == 1
    GovernanceStore(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA table_info(dp_tasks)").fetchall() == before_columns
        assert conn.execute("SELECT * FROM dp_tasks").fetchall() == before_rows
        assert conn.execute("SELECT count(*) FROM dp_task_runs").fetchone()[0] == 1


def test_run_registration_uses_real_run_and_latest_attempt_and_rejects_rebinding(tmp_path):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    task = scope()
    with store.connect() as conn:
        conn.execute(
            "INSERT INTO dp_tasks VALUES (?,?,?,?,?,?,?)",
            (task.task_id, task.user_id, task.project_id, task.session_id, "RUNNING", None, 100),
        )
    store.register_run(task, "devpilot-publish-issue", "native-one", task.session_id)
    first = store.current_run(task.task_id)
    assert first["native_run_id"] == "native-one" and first["attempt_no"] == 1
    store.register_run(task, "devpilot-publish-issue", "native-one", task.session_id)
    store.register_run(task, "devpilot-publish-issue", "native-two", task.session_id, attempt_no=2)
    assert store.current_run(task.task_id)["native_run_id"] == "native-two"
    with pytest.raises(ConflictError):
        store.register_run(task, "devpilot-publish-issue", "replacement", task.session_id)
    with pytest.raises(ConflictError):
        store.register_run(scope(task="other"), "devpilot-publish-issue", "native-one", "s-other")
    with pytest.raises(ConflictError):
        store.register_run(
            task.model_copy(update={"user_id": "bob"}),
            "devpilot-publish-issue",
            "native-three",
            task.session_id,
            3,
        )
    with pytest.raises(NotFoundError):
        store.current_run("missing")


def test_shared_transaction_rolls_back_guard_changes_and_reads_native_approval(tmp_path):
    path = tmp_path / "db.sqlite"
    store = GovernanceStore(path, clock=lambda: 100)
    action = create(store)
    db = SqliteDb(db_file=str(path))
    db.create_approval(
        dict(
            id=action["approval_id"],
            run_id="r",
            session_id="s",
            status="pending",
            source_type="workflow",
            pause_type="step",
            context={"action_id": action["id"]},
        )
    )
    with pytest.raises(RuntimeError):
        with store.connect(immediate=True) as conn:
            conn.execute(
                "UPDATE dp_action_guards SET state='ready' WHERE approval_id=?",
                (action["approval_id"],),
            )
            assert store.get_guard(action["approval_id"], conn=conn)["state"] == "ready"
            assert store.get_action(action["id"], conn=conn)["id"] == action["id"]
            assert store.get_approval(action["approval_id"], conn=conn)["context"] == {
                "action_id": action["id"]
            }
            raise RuntimeError("rollback")
    assert store.get_guard(action["approval_id"])["state"] == "pending"
    with pytest.raises(NotFoundError):
        store.get_approval("missing")
    with pytest.raises(NotFoundError):
        store.get_action("missing")
    with pytest.raises(NotFoundError):
        store.get_guard("missing")


def test_revision_preserves_old_snapshot_and_replaces_approval_atomically(tmp_path):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    old = create(store)
    revised = store.revise_action(old["id"], dict(PAYLOAD, title="Revised title"), 1, "revision-1")
    assert revised["version"] == 2 and revised["supersedes_action_id"] == old["id"]
    for field in ("id", "task_id", "approval_id", "operation_id", "content_hash"):
        assert revised[field] != old[field]
    assert revised["payload"]["title"] == "Revised title"
    assert store.get_action(old["id"])["payload"] == old["payload"]
    assert store.get_guard(old["approval_id"])["state"] == "revoked"
    assert store.get_guard(revised["approval_id"])["state"] == "pending"
    assert (
        store.revise_action(old["id"], dict(PAYLOAD, title="Revised title"), 1, "revision-1")
        == revised
    )
    with pytest.raises(ConflictError):
        store.revise_action(old["id"], dict(PAYLOAD, title="Other title"), 1, "revision-1")
    with pytest.raises(ConflictError):
        store.revise_action(revised["id"], PAYLOAD, 1, "revision-2")


def test_consumed_action_cannot_be_revised(tmp_path):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    action = create(store)
    with store.connect() as conn:
        conn.execute(
            "UPDATE dp_action_guards SET state='consumed' WHERE approval_id=?",
            (action["approval_id"],),
        )
    with pytest.raises(ConflictError):
        store.revise_action(action["id"], dict(PAYLOAD, title="Revised title"), 1, "revision")
    assert len(store.list_actions("default")) == 1


def test_native_initialization_has_one_durable_claim_and_failed_does_not_restart(tmp_path):
    path = tmp_path / "db.sqlite"
    store = GovernanceStore(path, clock=lambda: 100)
    action = create(store)
    with ThreadPoolExecutor(max_workers=6) as workers:
        claims = list(
            workers.map(
                lambda _: GovernanceStore(path).claim_initialization(action["id"]), range(12)
            )
        )
    assert sum(claims) == 1
    assert store.get_action(action["id"])["native_init_state"] == "initializing"
    store.set_initialization_state(action["id"], "failed")
    store.set_initialization_state(action["id"], "failed")
    assert not GovernanceStore(path).claim_initialization(action["id"])
    with pytest.raises(ConflictError):
        store.set_initialization_state(action["id"], "paused")


@pytest.mark.parametrize(
    "changes",
    [
        {"title": ""},
        {"title": "x" * 251},
        {"body": "x" * 20001},
        {"evidence": []},
        {"evidence": ["x"] * 26},
        {"risk": "x" * 1001},
        {"repository": "https://example.test/owner/repo"},
        {"assignees": ["bob"]},
    ],
)
def test_invalid_payload_cannot_create_snapshot(tmp_path, changes):
    store = GovernanceStore(tmp_path / "db.sqlite", clock=lambda: 100)
    with pytest.raises(ValueError):
        create(store, payload=dict(PAYLOAD, **changes))
    assert store.list_actions("default") == []
