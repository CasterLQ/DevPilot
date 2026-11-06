import json
import os
import time
from pathlib import Path
from uuid import uuid4

import pytest
from test_product_api import product as product

from devpilot.contracts import TaskScope
from devpilot.governance.store import GovernanceStore


def get(e, endpoint="dashboard", user="alice", **params):
    return e.client.get(
        "/devpilot/" + endpoint,
        headers=e.headers[user],
        params={"project_id": "default", **params},
    )


def approval(e, name, *, user="alice", project_id="default", state="pending"):
    store = GovernanceStore(e.settings.db_file)
    action = store.create_action(
        TaskScope(user_id=user, project_id=project_id, session_id=name, task_id=name),
        {"task_id": "source-" + name, "run_id": "source-run", "report_hash": "fixture"},
        {
            "repository": "synthetic/repository",
            "title": "Synthetic governance fixture",
            "body": "Controlled fixture only",
            "evidence": ["fixture:source"],
            "risk": "Test fixture",
        },
        name,
        time.time() + 3600,
    )
    with store.connect() as conn:
        conn.execute(
            "UPDATE dp_action_guards SET state=? WHERE action_id=?", (state, action["action_id"])
        )
    return action


def emit(e, scope, kind, *, status=None, timestamp=200, duration=10, usage=None, **summary):
    e.sink.emit(
        scope,
        "Reviewer",
        kind,
        status=status or ("failed" if kind.endswith("failed") else "succeeded"),
        timestamp=timestamp,
        duration_ms=duration,
        usage=usage or {},
        estimated_tokens=99999,
        summary=summary,
    )


def test_dashboard_snapshot_counts_windows_recent_and_safe_scope(product):
    e = product
    e.seed("completed", started=100, summary="Password=synthetic-hide " + "x" * 200)
    e.seed("insufficient", started=101, outcome="insufficient_evidence")
    e.seed("failed", started=102, status="ERROR")
    e.seed("active", started=103, status="RUNNING")
    e.seed("paused", started=104, status="PAUSED", workflow_id="devpilot-publish-issue")
    e.seed("boundary-excluded", started=105)
    e.seed("foreign", user="bob")
    e.seed("foreign-project", project_id="other")
    approval(e, "mine")
    approval(e, "theirs", user="bob")
    approval(e, "other", project_id="other")
    response = get(e, started_from=100, started_before=105)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["task_counts"] == {
        "total": 5,
        "by_lifecycle": {
            "pending": 0,
            "running": 1,
            "completed": 2,
            "failed": 1,
            "cancelled": 0,
            "paused": 0,
            "waiting_approval": 1,
            "recovering": 0,
            "cancel_requested": 0,
            "reconciliation_required": 0,
        },
    }
    assert [item["task_id"] for item in data["recent_tasks"]] == [
        "paused",
        "active",
        "failed",
        "insufficient",
        "completed",
    ]
    assert data["pending_approvals"] == {
        "count": 1,
        "state": "pending",
        "scope": "own",
        "time_basis": "current_all_time",
    }
    assert data["time_basis"] == "task_started_at"
    assert data["window"] == {"started_from": 100, "started_before": 105}
    assert data["generated_at"] > 0
    assert all(len(item["summary"]) <= 160 for item in data["recent_tasks"])
    assert "synthetic-hide" not in response.text and "foreign" not in response.text
    assert "synthetic-model-secret-do-not-show" not in response.text
    assert get(e, user="bob").json()["task_counts"]["total"] == 1
    assert get(e, project_id="other").json()["task_counts"]["total"] == 1


def test_dashboard_roles_empty_and_recent_limit(product):
    e = product
    approval(e, "alice")
    approval(e, "bob", user="bob")
    for i in range(11):
        e.seed(f"t-{i:02}", started=100 + i)
    e.auth.create_user("viewer")
    e.auth.set_roles("viewer", "default", ["viewer"])
    e.headers["viewer"] = {"Authorization": "Bearer " + e.auth.issue_token("viewer")}
    viewer = get(e, user="viewer").json()
    assert viewer["task_counts"]["total"] == 0 and viewer["pending_approvals"] is None
    assert viewer["recent_tasks"] == []
    approver = get(e, user="approver").json()
    assert approver["task_counts"] is None and approver["recent_tasks"] is None
    assert approver["pending_approvals"]["count"] == 2
    assert approver["pending_approvals"]["scope"] == "project"
    assert "t-00" not in json.dumps(approver)
    assert get(e, "observability/summary", user="approver").status_code == 403
    assert len(get(e).json()["recent_tasks"]) == 8
    e.auth.set_roles("alice", "default", ["developer", "approver"])
    combined = get(e).json()
    assert combined["task_counts"]["total"] == 11
    assert combined["pending_approvals"]["count"] == 2


@pytest.mark.parametrize("endpoint", ["dashboard", "observability/summary"])
@pytest.mark.parametrize(
    "params",
    [
        {"started_from": -1},
        {"started_before": "nan"},
        {"started_from": "inf"},
        {"started_from": 10, "started_before": 10},
        {"started_from": 11, "started_before": 10},
        {"project_id": ""},
    ],
)
def test_insight_query_validation(product, endpoint, params):
    assert get(product, endpoint, **params).status_code == 422


def test_insight_authentication_and_project_rejection(product):
    e = product
    for path in ("dashboard", "observability/summary"):
        assert (
            e.client.get("/devpilot/" + path, params={"project_id": "default"}).status_code == 401
        )
        assert get(e, path, project_id="unknown").status_code == 404
        assert get(e, path, user_id="bob").status_code == 404
        assert e.client.get("/devpilot/" + path, headers=e.headers["alice"]).status_code == 422


def test_summary_latest_binding_usage_roles_tools_and_parallel_durations(product):
    e = product
    scope = e.seed("metrics", started=100, updated=200)
    # These belong to an old attempt and must disappear from the latest-attempt summary.
    emit(e, scope, "model_completed", usage={"total_tokens": 700})
    with e.sink.connect() as conn:
        conn.execute(
            "INSERT INTO dp_task_runs VALUES (?,?,?,?,?,?)",
            (scope.task_id, 2, "devpilot-analysis", "latest-session", "latest-run", "analysis"),
        )
    for usage, duration in [({"total_tokens": 0}, 300), ({"total_tokens": 20}, 400), ({}, 50)]:
        emit(
            e,
            scope,
            "model_completed",
            usage=usage,
            duration=duration,
            measurement="agent_run_including_tools",
        )
    emit(e, scope, "model_failed", duration=70, measurement="agent_run_including_tools")
    emit(
        e,
        scope,
        "tool_completed",
        tool="read_project_file",
        transport="mcp",
        server_id="project-readonly",
        duration=20,
    )
    emit(e, scope, "tool_failed", tool="get_project_summary", duration=30)
    emit(e, scope, "tool_completed", tool="search_project_knowledge", duration=40)
    emit(e, scope, "tool_completed", status="unknown", tool="read_project_file", duration=5)
    emit(e, scope, "task_completed", timestamp=101, duration=999999)
    # Persist a stale identity/binding next to otherwise valid events.
    for field, value in [
        ("user_id", "bob"),
        ("project_id", "other"),
        ("run_id", "wrong"),
        ("session_id", "wrong"),
        ("attempt_no", 1),
        ("workflow_id", "wrong"),
        ("task_id", "wrong"),
    ]:
        event = dict(
            scope.model_dump(),
            event_id=str(uuid4()),
            run_id="latest-run",
            session_id="latest-session",
            workflow_id="devpilot-analysis",
            attempt_no=2,
            event_type="model_completed",
            status="succeeded",
            timestamp=200,
            duration_ms=10,
            usage={"total_tokens": 10000},
            summary={},
        )
        event[field] = value
        with e.sink.connect() as conn:
            conn.execute(
                "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
                (event["event_id"], scope.task_id, json.dumps(event)),
            )
    e.seed("foreign", user="bob")
    e.seed("other-project", project_id="other")
    response = get(e, "observability/summary")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["coverage"] == {"task_count": 1, "attempt_count": 1}
    assert data["terminal_tools"] == {
        "unit": "terminal_event",
        "total": 4,
        "completed": 2,
        "failed": 1,
        "unclassified": 1,
        "attribution": {"recorded_mcp": 1, "legacy_mcp": 2, "other": 1},
    }
    assert data["role_executions"]["total"] == 4
    assert data["role_executions"]["completed"] == 3
    assert data["role_executions"]["failed"] == 1
    assert data["provider_request_count"] is None and data["cost"] is None
    assert data["usage"] == {
        "reported_total_tokens": 20,
        "sample_count": 2,
        "eligible_count": 4,
        "coverage_unit": "role_terminal_event",
    }
    assert data["durations"]["role_execution"]["sum_ms"] == 820
    assert data["durations"]["role_execution"]["sample_count"] == 4
    assert data["durations"]["tool_call"]["sum_ms"] == 95
    assert data["durations"]["task_wall_clock"]["sum_ms"] == 1000
    assert data["durations"]["provider_request"] is None
    # Exact usage assertions above exclude both stale usage and context estimates.
    assert "estimated_tokens" not in response.text
    assert data["trend"]["bucket_seconds"] == 3600
    assert sum(b["coverage"]["task_count"] for b in data["trend"]["buckets"]) == 1
    assert sum(b["usage"]["reported_total_tokens"] or 0 for b in data["trend"]["buckets"]) == 20


@pytest.mark.parametrize(
    "usage,expected",
    [
        ({}, None),
        ({"total_tokens": 0}, 0),
        ({"estimated_tokens": 123}, None),
        ({"total_tokens": -1}, None),
        ({"total_tokens": True}, None),
        ({"total_tokens": "10"}, None),
    ],
)
def test_usage_missing_zero_and_invalid_are_distinct(product, usage, expected):
    e = product
    scope = e.seed("task")
    emit(e, scope, "model_completed", usage=usage)
    data = get(e, "observability/summary").json()
    assert data["usage"]["reported_total_tokens"] == expected
    assert data["usage"]["eligible_count"] == 1
    assert data["usage"]["sample_count"] == int(expected is not None)
    assert data["durations"]["role_execution"]["sample_count"] == 0


def test_summary_empty_workflow_windows_and_utc_trend(product):
    e = product
    empty = get(e, "observability/summary").json()
    assert empty["coverage"]["task_count"] == 0
    assert empty["usage"]["reported_total_tokens"] is None
    assert empty["durations"]["task_wall_clock"]["mean_ms"] is None
    assert empty["trend"]["buckets"] == []
    for i, started in enumerate((0, 3600, 7200, 100 * 86400)):
        scope = e.seed(f"time-{i}", started=started, updated=started + 2)
        # Event time lies outside the task selection window, but belongs to the selected task.
        emit(e, scope, "model_completed", timestamp=9999999, usage={"total_tokens": i})
    data = get(e, "observability/summary", started_from=0, started_before=7200).json()
    assert data["coverage"]["task_count"] == 2
    assert data["usage"]["reported_total_tokens"] == 1
    assert [b["started_from"] for b in data["trend"]["buckets"]] == [0, 3600]
    assert all(b["started_before"] - b["started_from"] == 3600 for b in data["trend"]["buckets"])
    assert (
        get(e, "observability/summary", workflow_id="unknown").json()["coverage"]["task_count"] == 0
    )
    all_time = get(e, "observability/summary").json()["trend"]
    assert all_time["bucket_seconds"] % 86400 == 0
    assert len(all_time["buckets"]) <= 121


def test_invalid_durations_and_reversed_terminal_time_expose_coverage(product):
    e = product
    scope = e.seed("bad-time", started=100, updated=99)
    emit(e, scope, "tool_completed", tool="read_project_file")
    emit(e, scope, "model_completed", measurement="agent_run_including_tools")
    with e.sink.connect() as conn:
        conn.execute(
            "UPDATE dp_trace_events SET event=json_remove(event,'$.duration_ms') "
            "WHERE json_extract(event,'$.event_type')='tool_completed'"
        )
        conn.execute(
            "UPDATE dp_trace_events SET event=json_set(event,'$.duration_ms',-1) "
            "WHERE json_extract(event,'$.event_type')='model_completed'"
        )
    data = get(e, "observability/summary").json()["durations"]
    for kind in ("tool_call", "role_execution", "task_wall_clock"):
        assert data[kind]["eligible_count"] == 1
        assert data[kind]["sample_count"] == 0 and data[kind]["mean_ms"] is None


def test_boolean_metric_values_are_not_numeric_measurements(product):
    e = product
    scope = e.seed("bool-metrics")
    emit(e, scope, "tool_completed", tool="read_project_file")
    with e.sink.connect() as conn:
        conn.execute(
            "UPDATE dp_trace_events SET event=json_set(event,'$.duration_ms',json('true')) "
            "WHERE json_extract(event,'$.event_type')='tool_completed'"
        )
    metrics = get(e, "observability/summary").json()
    assert metrics["terminal_tools"]["total"] == 1
    assert metrics["durations"]["tool_call"]["sample_count"] == 0


@pytest.mark.parametrize("value,count", [(1e308, 2), (float.fromhex("0x1.fffffffffffffp+1023"), 3)])
def test_duration_overflow_preserves_finite_mean_and_coverage(value, count):
    from devpilot.insight_metrics import durations

    result = durations([value] * count, count, "tool_invocation")
    assert result["sum_ms"] is None
    assert result["mean_ms"] == value
    assert result["sample_count"] == count


def test_large_finite_window_has_bounded_finite_trend(product):
    e = product
    e.seed("ordinary")
    upper = 1.7976931348623153e308
    response = get(e, "observability/summary", started_from=0, started_before=upper)
    assert response.status_code == 200, response.text
    trend = response.json()["trend"]
    assert len(trend["buckets"]) <= 121
    assert trend["buckets"][-1]["started_before"] == upper
    assert sum(b["coverage"]["task_count"] for b in trend["buckets"]) == 1


@pytest.mark.parametrize("endpoint", ["dashboard", "observability/summary"])
def test_role_change_during_actual_snapshot_is_rejected(product, monkeypatch, endpoint):
    e = product
    e.seed("private")
    with e.sink.connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
    queries = e.client.app.state.insights
    original = queries._tasks

    def changed(conn, params):
        result = original(conn, params)
        e.auth.set_roles("alice", "default", ["approver"])
        return result

    monkeypatch.setattr(queries, "_tasks", changed)
    response = get(e, endpoint)
    assert response.status_code == 409
    assert "private" not in response.text


@pytest.mark.parametrize(
    "mutation,expected", [("roles", 409), ("revoke", 401), ("disable", 401), ("remove", 404)]
)
def test_fresh_authorization_after_snapshot(product, monkeypatch, mutation, expected):
    e = product
    e.seed("visible-before-change")
    queries = e.client.app.state.insights
    original = queries._verify_scope

    def changed(principal, project_id, scope):
        if mutation == "roles":
            e.auth.set_roles("alice", "default", ["viewer"])
        elif mutation == "remove":
            e.auth.set_roles("alice", "default", [])
        elif mutation == "revoke":
            e.auth.revoke_token(principal.credential_id)
        else:
            e.auth.set_active("alice", False)
        return original(principal, project_id, scope)

    monkeypatch.setattr(queries, "_verify_scope", changed)
    response = get(e)
    assert response.status_code == expected
    assert "visible-before-change" not in response.text


def test_one_sqlite_snapshot_across_counts_and_recent_reads(product, monkeypatch):
    e = product
    e.seed("original")
    approval(e, "original-approval")
    with e.sink.connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
    queries = e.client.app.state.insights
    original = queries._pending_count

    def concurrent(conn, principal, project_id, scope):
        e.seed("concurrent")
        approval(e, "new-approval")
        return original(conn, principal, project_id, scope)

    monkeypatch.setattr(queries, "_pending_count", concurrent)
    data = get(e).json()
    assert data["task_counts"]["total"] == len(data["recent_tasks"]) == 1
    assert data["pending_approvals"]["count"] == 1


def test_dashboard_business_state_ignores_native_pause(product):
    e = product
    scope = e.seed("governed", workflow_id="devpilot-publish-issue")
    action = approval(e, "governed")
    with e.sink.connect() as conn:
        conn.execute(
            "UPDATE dp_operations SET state='succeeded' WHERE action_id=?", (action["action_id"],)
        )
    from sqlalchemy import text

    with e.db.Session() as session:
        session.execute(
            text(
                "UPDATE agno_runs SET run_data=json_set(run_data,'$.status','PAUSED') WHERE run_id='run-governed'"
            )
        )
        session.commit()
    assert e.sink.result(scope)["task_completed"] is True
    assert get(e).json()["task_counts"]["by_lifecycle"]["completed"] == 1


def test_real_mock_flow_openapi_and_safe_evidence(product):
    e = product
    response = e.client.post(
        "/devpilot/tasks",
        headers=e.headers["alice"],
        json={"project_id": "default", "message": "报告使用 JSON"},
    )
    assert response.status_code == 200 and response.json()["task_completed"]
    import shutil

    from devpilot.knowledge import ProjectKnowledge

    e.settings.workspace_root.mkdir(parents=True, exist_ok=True)
    e.settings.knowledge_dir.mkdir(parents=True, exist_ok=True)
    backend = Path(__file__).resolve().parents[1]
    shutil.copyfile(backend / "data/workspace/repo.json", e.settings.workspace_root / "repo.json")
    (e.settings.workspace_root / "README.md").write_text(
        "Synthetic retry timeout workspace", encoding="utf-8"
    )
    shutil.copyfile(
        backend / "data/knowledge/reliability.md", e.settings.knowledge_dir / "reliability.md"
    )
    ProjectKnowledge(e.settings.knowledge_dir, e.settings.vector_dir).reindex()
    analyzed = e.client.post(
        "/devpilot/tasks",
        headers=e.headers["alice"],
        json={"project_id": "default", "message": "分析仓库 retry timeout reliability 风险"},
    )
    assert analyzed.status_code == 200 and analyzed.json()["task_completed"], analyzed.text
    dashboard = get(e)
    summary = get(e, "observability/summary")
    assert dashboard.status_code == summary.status_code == 200
    assert dashboard.json()["task_counts"]["total"] == 2
    assert summary.json()["coverage"]["task_count"] == 2
    assert summary.json()["terminal_tools"]["attribution"]["recorded_mcp"] > 0
    assert summary.json()["role_executions"]["total"] > 0
    paths = e.client.get("/openapi.json").json()["paths"]
    assert all(p in paths for p in ("/devpilot/dashboard", "/devpilot/observability/summary"))
    for response in (dashboard, summary):
        assert "synthetic-model-secret-do-not-show" not in response.text
        assert '"messages"' not in response.text and '"context_manifest"' not in response.text
    if output := os.environ.get("DEVPILOT_INSIGHTS_EVIDENCE"):
        Path(output).write_text(
            json.dumps(
                {
                    "mode": "isolated real ASGI application and persistent SQLite; Mock workflow",
                    "paid_model_calls": 0,
                    "external_writes": 0,
                    "dashboard": dashboard.json(),
                    "observability_summary": summary.json(),
                    "p3_quality_status": "not_passed",
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
