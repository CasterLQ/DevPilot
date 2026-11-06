import json
from types import SimpleNamespace

import pytest
from agno.db.sqlite import SqliteDb
from agno.run.workflow import WorkflowRunOutput
from agno.session.workflow import WorkflowSession
from fastapi.testclient import TestClient

from devpilot.config import Settings
from devpilot.contracts import TaskScope
from devpilot.main import create_app
from devpilot.observability import TraceSink
from devpilot.projects import ProjectRegistry
from devpilot.scope import ScopeService


@pytest.fixture
def product(tmp_path):
    projects = tmp_path / "projects.json"
    projects.write_text(
        json.dumps(
            [
                {
                    "project_id": "other",
                    "workspace_root": "other/workspace",
                    "knowledge_dir": "other/knowledge",
                    "vector_dir": "other/vectors",
                }
            ]
        ),
        encoding="utf-8",
    )
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "product.db").as_posix(),
        projects_file=projects,
        workspace_root=tmp_path / "workspace",
        knowledge_dir=tmp_path / "knowledge",
        vector_dir=tmp_path / "vectors",
        model_api_key="synthetic-model-secret-do-not-show",
    )
    app = create_app(settings)
    auth = app.state.auth_service
    headers = {}
    for user, role in [("alice", "developer"), ("bob", "developer"), ("approver", "approver")]:
        auth.create_user(user)
        for project_id in ("default", "other"):
            auth.set_roles(user, project_id, [role])
        headers[user] = {"Authorization": "Bearer " + auth.issue_token(user)}
    sink = TraceSink(settings.db_file, secrets=(settings.model_api_key.get_secret_value(),))
    db = SqliteDb(db_file=str(settings.db_file))
    scopes = ScopeService(db, ProjectRegistry(settings))

    def seed(
        task_id,
        *,
        user="alice",
        project_id="default",
        session="shared",
        started=100,
        updated=200,
        summary="Archive report",
        message="Explain archive policy",
        outcome="completed",
        status="COMPLETED",
        workflow_id="devpilot-analysis",
    ):
        bound = scopes.bind(user, project_id, session)
        scope = bound.model_copy(update={"task_id": task_id})
        run_id = "run-" + task_id
        sink.bind(scope, native_run_id=run_id, workflow_id=workflow_id)
        content = {
            "outcome": outcome,
            "task_completed": outcome == "completed",
            "issues": [],
            "project_id": project_id,
            "task_id": task_id,
        }
        db.upsert_session(
            WorkflowSession(session_id=scope.session_id, user_id=user, workflow_id=workflow_id)
        )
        db.upsert_run(
            WorkflowRunOutput(
                run_id=run_id,
                session_id=scope.session_id,
                user_id=user,
                workflow_id=workflow_id,
                input=message,
                content=content,
                status="COMPLETED",
            ),
            session_id=scope.session_id,
            user_id=user,
        )
        sink.emit(scope, "Planner", "plan_selected", summary={"plan": {"reason": summary}})
        if status == "COMPLETED":
            sink.finish(scope, content)
        elif status == "ERROR":
            sink.finish(scope, failed=True)
        else:
            with sink.connect() as conn:
                conn.execute("UPDATE dp_tasks SET status=? WHERE task_id=?", (status, task_id))
        with sink.connect() as conn:
            conn.execute("UPDATE dp_tasks SET started_at=? WHERE task_id=?", (started, task_id))
            conn.execute(
                "UPDATE dp_trace_events SET event=json_set(event,'$.timestamp',?) WHERE task_id=?",
                (updated, task_id),
            )
        return scope

    with TestClient(app) as client:
        yield SimpleNamespace(
            settings=settings,
            auth=auth,
            headers=headers,
            sink=sink,
            db=db,
            scopes=scopes,
            seed=seed,
            client=client,
        )


def get(env, path, user="alice", **params):
    return env.client.get(
        "/devpilot/" + path, headers=env.headers[user], params={"project_id": "default", **params}
    )


def test_tasks_are_authorized_searchable_and_stably_paginated(product):
    e = product
    e.seed("a", summary="Archive 100%_quoted")
    e.seed("b", outcome="insufficient_evidence")
    e.seed("foreign", user="bob")
    e.seed("other-project", project_id="other")
    e.db.upsert_session(
        WorkflowSession(session_id="unbound", user_id="alice", workflow_id="devpilot-analysis")
    )
    first = get(e, "tasks", limit=1).json()
    assert first["total"] == 2 and first["items"][0]["task_id"] == "b"
    assert first["items"][0]["status"] == "COMPLETED"
    second = get(e, "tasks", limit=1, offset=1).json()
    assert second["items"][0]["task_id"] == "a"
    assert second["items"][0]["summary"] == "Archive 100%_quoted"
    assert get(e, "tasks", q="%_").json()["total"] == 1
    assert get(e, "tasks", q="' OR 1=1 --").json()["total"] == 0
    assert get(e, "tasks", offset=200).json()["items"] == []
    assert get(e, "tasks", project_id="other").json()["total"] == 1
    assert get(e, "tasks", user="bob").json()["total"] == 1


def test_sessions_group_only_bound_tasks_and_return_exact_turns(product):
    e = product
    scope = e.seed("a", started=100, message="First user turn")
    e.seed("b", started=101, message="Second user turn")
    e.seed("other", session="different", updated=200)
    e.seed("foreign", user="bob")
    page = get(e, "sessions", limit=1).json()
    all_sessions = get(e, "sessions").json()["items"]
    assert page["total"] == 2
    assert [s["session_id"] for s in all_sessions] == sorted(
        [s["session_id"] for s in all_sessions], reverse=True
    )
    shared = next(s for s in all_sessions if s["session_id"] == scope.session_id)
    assert shared["task_count"] == 2 and shared["last_task_id"] == "b"
    assert shared["updated_at"] == 200 and shared["title"] == "Archive report"
    assert get(e, "sessions", q="Archive").json()["total"] == 2
    assert get(e, "sessions", q="%_").json()["total"] == 0
    detail = get(e, "sessions/" + scope.session_id, limit=1).json()
    assert detail["total"] == 2 and detail["items"][0]["user_message"] == "First user turn"
    assert detail["items"][0]["task"] == get(e, "tasks/a").json()
    later = get(e, "sessions/" + scope.session_id, limit=1, offset=1).json()
    assert later["items"][0]["user_message"] == "Second user turn"
    assert get(e, "sessions/" + scope.session_id, offset=100).json()["items"] == []


def test_current_attempt_defines_session_and_run_without_duplicate_tasks(product):
    e = product
    scope = e.seed("a")
    newer = e.scopes.bind("alice", "default", "resumed")
    e.db.upsert_session(
        WorkflowSession(
            session_id=newer.session_id, user_id="alice", workflow_id="devpilot-analysis"
        )
    )
    e.db.upsert_run(
        WorkflowRunOutput(
            run_id="resumed-run",
            session_id=newer.session_id,
            user_id="alice",
            workflow_id="devpilot-analysis",
            input="Resumed input",
            status="COMPLETED",
            content={"issues": []},
        ),
        session_id=newer.session_id,
        user_id="alice",
    )
    with e.sink.connect() as conn:
        conn.execute(
            "INSERT INTO dp_task_runs VALUES (?,?,?,?,?,?)",
            ("a", 2, "devpilot-analysis", newer.session_id, "resumed-run", "analysis"),
        )
    task = get(e, "tasks").json()
    assert task["total"] == 1
    assert task["items"][0]["run_id"] == "resumed-run"
    assert task["items"][0]["session_id"] == newer.session_id
    assert get(e, "sessions/" + scope.session_id).status_code == 404
    assert (
        get(e, "sessions/" + newer.session_id).json()["items"][0]["user_message"] == "Resumed input"
    )


@pytest.mark.parametrize("kind", ["foreign_user", "foreign_project", "forged", "unbound"])
def test_session_inaccessible_ids_have_uniform_404(product, kind):
    e = product
    if kind == "foreign_user":
        session_id = e.seed("hidden", user="bob").session_id
    elif kind == "foreign_project":
        session_id = e.seed("hidden", project_id="other").session_id
    elif kind == "unbound":
        session_id = "unbound-session"
        e.db.upsert_session(
            WorkflowSession(session_id=session_id, user_id="alice", workflow_id="devpilot-analysis")
        )
    else:
        session_id = "dp-forged"
    assert get(e, "sessions/" + session_id).status_code == 404


@pytest.mark.parametrize("endpoint", ["tasks", "sessions", "sessions/missing"])
def test_authentication_role_and_revocation_are_checked_on_each_query(product, endpoint):
    e = product
    assert e.client.get("/devpilot/" + endpoint).status_code == 401
    assert get(e, endpoint, user="approver").status_code == 403
    e.auth.set_roles("alice", "default", [])
    assert get(e, endpoint).status_code == 404
    e.auth.set_roles("alice", "default", ["developer"])
    token = e.headers["alice"]["Authorization"].split()[1]
    e.auth.revoke_token(e.auth.authenticate(token).credential_id)
    assert get(e, endpoint).status_code == 401


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"q": "x" * 201}])
def test_invalid_pagination_and_search_rejected(product, params):
    assert get(product, "tasks", **params).status_code == 422
    assert get(product, "sessions", **params).status_code == 422


def test_required_project_and_identity_override(product):
    e = product
    for endpoint in ("tasks", "sessions", "sessions/missing"):
        assert e.client.get("/devpilot/" + endpoint, headers=e.headers["alice"]).status_code == 422
        assert get(e, endpoint, user_id="bob").status_code == 404
        assert get(e, endpoint, project_id="unknown").status_code == 404


def test_safe_summary_input_and_missing_native_run(product):
    e = product
    scope = e.seed(
        "a",
        summary="Authorization: Bearer synthetic-hidden summary%_",
        message="secret=synthetic-model-secret-do-not-show",
    )
    page = get(e, "tasks")
    assert "synthetic-hidden" not in page.text
    assert get(e, "tasks", q="synthetic-hidden").json()["total"] == 0
    detail = get(e, "sessions/" + scope.session_id)
    assert "synthetic-model-secret-do-not-show" not in detail.text
    assert "[REDACTED]" in detail.json()["items"][0]["user_message"]
    assert "messages" not in detail.json()["items"][0]["task"]
    pending = TaskScope(
        user_id="alice", project_id="default", session_id="not-yet-saved", task_id="pending"
    )
    e.sink.bind(pending)
    assert get(e, "sessions/" + pending.session_id).json()["items"][0]["user_message"] is None


def test_empty_history_and_structured_native_input_do_not_expose_context(product):
    e = product
    assert get(e, "tasks").json() == {"items": [], "total": 0, "limit": 20, "offset": 0}
    assert get(e, "sessions").json() == {"items": [], "total": 0, "limit": 20, "offset": 0}
    scope = e.seed(
        "structured",
        message={"messages": [{"role": "system", "content": "synthetic-private-system"}]},
    )
    response = get(e, "sessions/" + scope.session_id)
    assert response.json()["items"][0]["user_message"] is None
    assert "synthetic-private-system" not in response.text
    assert set(response.json()["items"][0]) == {"task", "user_message"}


def test_title_search_redaction_and_updated_at_use_persistent_data(product):
    e = product
    scope = e.seed("a", summary="Password=synthetic-only-secret " + "a" * 200)
    page = get(e, "sessions").json()
    assert page["items"][0]["updated_at"] == 200
    assert page == get(e, "sessions").json()
    assert len(page["items"][0]["title"]) <= 160
    assert "synthetic-only-secret" not in json.dumps(page)
    assert get(e, "sessions", q="synthetic-only-secret").json()["total"] == 0
    assert get(e, "sessions", q=scope.session_id).json()["total"] == 1


def test_disabled_account_and_viewer_read_role(product):
    e = product
    e.seed("a")
    e.auth.set_roles("alice", "default", ["viewer"])
    assert get(e, "tasks").status_code == 200
    e.auth.set_active("alice", False)
    assert get(e, "tasks").status_code == 401


def test_corrupt_native_identity_never_supplies_user_message(product):
    e = product
    scope = e.seed("a", message="synthetic-wrong-owner-input")
    with e.db.Session() as session:
        from sqlalchemy import text

        session.execute(text("UPDATE agno_runs SET user_id='bob' WHERE run_id='run-a'"))
        session.commit()
    detail = get(e, "sessions/" + scope.session_id).json()
    assert detail["items"][0]["user_message"] is None
    assert "synthetic-wrong-owner-input" not in json.dumps(detail)


def test_native_workflow_mismatch_never_supplies_user_message(product):
    from sqlalchemy import text

    e = product
    scope = e.seed("a", message="synthetic-internal-publish-input")
    with e.db.Session() as session:
        session.execute(
            text(
                "UPDATE agno_runs SET workflow_id='devpilot-publish-issue', "
                "run_data=json_set(run_data,'$.workflow_id','devpilot-publish-issue') "
                "WHERE run_id='run-a'"
            )
        )
        session.commit()
    response = get(e, "sessions/" + scope.session_id)
    assert response.status_code == 200
    assert response.json()["items"][0]["user_message"] is None
    assert "synthetic-internal-publish-input" not in response.text


def test_history_queries_read_bound_runs_without_loading_whole_native_session(product, monkeypatch):
    e = product
    scope = e.seed("a")
    e.seed("b")

    def forbid_full_session(*args, **kwargs):
        raise AssertionError("History page must use indexed bound-run reads")

    monkeypatch.setattr(SqliteDb, "get_session", forbid_full_session)
    assert get(e, "tasks").status_code == 200
    assert get(e, "sessions/" + scope.session_id).status_code == 200


def test_legacy_fallback_loads_a_scoped_session_once_per_page(product, monkeypatch):
    e = product
    scope = e.seed("a")
    e.seed("b")
    original = SqliteDb.get_session
    calls = []

    def legacy_session(self, *args, **kwargs):
        calls.append((args, kwargs))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(SqliteDb, "get_run", lambda *a, **k: None)
    monkeypatch.setattr(SqliteDb, "get_session", legacy_session)
    response = get(e, "sessions/" + scope.session_id)
    assert response.status_code == 200
    assert len(calls) == 1 and calls[0][1]["user_id"] == "alice"
    assert response.json()["total"] == 2


def test_supplied_native_run_cannot_attach_to_changed_binding(product):
    e = product
    scope = e.seed("a")
    stale = WorkflowRunOutput(run_id="stale", session_id=scope.session_id, user_id="alice")
    assert e.sink.result(scope, native_run=stale) is None


@pytest.mark.parametrize(
    "status,workflow",
    [
        ("ERROR", "devpilot-analysis"),
        ("PAUSED", "devpilot-publish-issue"),
        ("RECONCILIATION_REQUIRED", "devpilot-analysis"),
    ],
)
def test_summary_lifecycle_reuses_authoritative_task_view(product, status, workflow):
    e = product
    e.seed("a", status=status, workflow_id=workflow)
    summary = get(e, "tasks").json()["items"][0]
    view = get(e, "tasks/a").json()
    assert summary["status"] == view["status"] and summary["lifecycle"] == view["lifecycle"]


def test_openapi_and_real_persisted_two_turn_workflow(product):
    e = product
    paths = e.client.get("/openapi.json").json()["paths"]
    assert all(
        path in paths
        for path in ("/devpilot/tasks", "/devpilot/sessions", "/devpilot/sessions/{session_id}")
    )
    session = None
    for message in ("报告使用 JSON", "报告使用 Markdown"):
        body = {"project_id": "default", "message": message}
        if session:
            body["session_id"] = session
        response = e.client.post("/devpilot/tasks", headers=e.headers["alice"], json=body)
        assert response.status_code == 200, response.text
        session = response.json()["session_id"]
    detail = get(e, "sessions/" + session).json()
    assert detail["total"] == 2
    assert [x["user_message"] for x in detail["items"]] == ["报告使用 JSON", "报告使用 Markdown"]
    assert all(x["task"]["task_completed"] for x in detail["items"])
