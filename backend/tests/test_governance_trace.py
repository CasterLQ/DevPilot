import sqlite3
from types import SimpleNamespace

import pytest

from devpilot.contracts import TaskScope
from devpilot.observability import TaskTraceEvent, TraceSink


def second_attempt(sink, scope):
    with sqlite3.connect(sink.path) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS dp_task_runs(task_id TEXT,attempt_no INTEGER,"
            "workflow_id TEXT,native_session_id TEXT,native_run_id TEXT,purpose TEXT,"
            "PRIMARY KEY(task_id,attempt_no),UNIQUE(native_run_id))"
        )
        conn.execute(
            "INSERT INTO dp_task_runs(task_id,attempt_no,workflow_id,native_session_id,native_run_id,purpose) VALUES(?,?,?,?,?,?)",
            (
                scope.task_id,
                2,
                "devpilot-publish-issue",
                "native-session-2",
                "native-run-2",
                "github_issue",
            ),
        )


def test_registered_attempt_event_and_result_use_actual_native_binding(tmp_path, monkeypatch):
    sink = TraceSink(tmp_path / "trace.db")
    scope = TaskScope(
        user_id="alice", project_id="default", session_id="logical-session", task_id="logical-task"
    )
    sink.bind(scope)
    second_attempt(sink, scope)
    event = TaskTraceEvent(
        **scope.model_copy(update={"session_id": "native-session-2"}).model_dump(),
        run_id="native-run-2",
        attempt_no=2,
        workflow_id="devpilot-publish-issue",
        stage="Approval",
        event_type="task_paused",
        status="paused",
    )
    sink.record(event)
    view = sink.query(scope, scope.task_id)
    assert view["run_id"] == "native-run-2" and view["attempt_no"] == 2
    assert view["session_id"] == "native-session-2"
    with pytest.raises(ValueError):
        sink.record(event.model_copy(update={"run_id": "unregistered"}))
    with pytest.raises(ValueError):
        sink.record(event.model_copy(update={"user_id": "bob"}))
    observed = []
    monkeypatch.setattr(
        sink.db,
        "get_session",
        lambda session_id, **kw: (
            observed.append(session_id)
            or SimpleNamespace(
                runs=[
                    SimpleNamespace(
                        run_id="native-run-2", status="PAUSED", content={"task_completed": True}
                    )
                ]
            )
        ),
    )
    assert sink.result(scope)["content"] is None
    assert observed == ["native-session-2"]


def test_pause_has_no_terminal_success_and_hides_previous_content(tmp_path):
    sink = TraceSink(tmp_path / "trace.db")
    scope = TaskScope(user_id="alice", project_id="default", session_id="s", task_id="t")
    sink.bind(scope)
    sink.pause(scope)
    sink.pause(scope)
    view = sink.result(scope)
    assert view["status"] == "PAUSED" and view["task_completed"] is False
    assert [e["event_type"] for e in view["events"]] == ["task_started", "task_paused"]
    sink.finish(scope, {"outcome": "completed", "task_completed": True})
    assert sink.result(scope)["status"] == "PAUSED"
