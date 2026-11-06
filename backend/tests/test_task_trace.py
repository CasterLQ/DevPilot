import json
import logging

import pytest
from agno.models.response import ModelResponse
from auth_helpers import AuthenticatedClient as TestClient
from auth_helpers import synthetic_headers

from devpilot.main import create_app
from devpilot.models import DemoModel
from devpilot.workflow import build_workflow


def sse_events(text):
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


@pytest.fixture
def traced_client(p14_settings, p14_knowledge, monkeypatch):
    monkeypatch.setattr(
        "devpilot.api.build_workflow",
        lambda cfg, project_id="default": build_workflow(cfg, p14_knowledge, project_id),
    )
    with TestClient(create_app(p14_settings)) as client:
        yield client


def test_task_query_is_bound_scoped_and_durable(traced_client, p14_settings):
    body = dict(user_id="alice", project_id="default", message="分析仓库")
    response = traced_client.post("/devpilot/tasks", json=body)
    assert response.status_code == 200
    task = response.json()
    assert task["task_id"] == task["run_id"] == task["content"]["task_id"]
    query = traced_client.get(
        f"/devpilot/tasks/{task['task_id']}", params=dict(user_id="alice", project_id="default")
    )
    assert query.status_code == 200
    stored = query.json()
    assert stored["content"] == task["content"] and stored["task_completed"] is True
    assert stored["status"] == "COMPLETED"
    events = stored["events"]
    assert all(
        event["task_id"] == task["task_id"]
        and event["session_id"] == task["session_id"]
        and event["user_id"] == "alice"
        for event in events
    )
    tools = [
        event["summary"].get("tool") for event in events if event["event_type"] == "tool_completed"
    ]
    assert {
        "search_project_knowledge",
        "get_project_summary",
        "search_project_files",
        "read_project_file",
        "collect_project_evidence",
    } <= set(tools)
    assert any(event["event_type"] == "plan_selected" for event in events)
    assert any(event["event_type"] == "review_decision" for event in events)
    models = [event for event in events if event["event_type"] == "model_completed"]
    assert {event["stage"] for event in models} >= {"Planner", "Research", "Developer", "Reviewer"}
    assert all(event["duration_ms"] >= 0 and "model_id" in event["summary"] for event in models)
    context = next(
        event
        for event in events
        if event["event_type"] == "context_prepared" and event["stage"] == "Reviewer"
    )
    assert context["source_refs"] and context["estimated_tokens"] > 0 and context["usage"] == {}
    for params in (dict(user_id="bob"), dict(user_id="alice", project_id="other")):
        assert traced_client.get(
            f"/devpilot/tasks/{task['task_id']}", params=params
        ).status_code in (404, 422)
    assert (
        traced_client.get("/devpilot/tasks/unbound", params=dict(user_id="alice")).status_code
        == 404
    )
    # A new app/sink instance reads persisted native content and application events.
    with TestClient(create_app(p14_settings)) as fresh:
        assert (
            fresh.get(f"/devpilot/tasks/{task['task_id']}", params=dict(user_id="alice")).json()
            == stored
        )


def test_business_sse_matches_query_and_database(traced_client):
    response = traced_client.post(
        "/devpilot/tasks", json=dict(user_id="streamer", message="分析仓库", stream=True)
    )
    assert response.status_code == 200 and response.headers["content-type"].startswith(
        "text/event-stream"
    )
    events = sse_events(response.text)
    assert events[0]["event_type"] == "task_started"
    assert events[-1]["event_type"] == "task_completed"
    result = events[-1]["result"]
    stored = traced_client.get(
        f"/devpilot/tasks/{result['task_id']}", params=dict(user_id="streamer")
    ).json()
    assert (
        result["content"] == stored["content"]
        and result["outcome"] == stored["outcome"] == "completed"
    )
    assert [event["event_id"] for event in events] == [
        event["event_id"] for event in stored["events"]
    ]
    assert len({event["event_id"] for event in events}) == len(events)


def test_insufficient_evidence_is_not_business_success(p14_settings, monkeypatch):
    class Empty:
        def search(self, query):
            return []

    monkeypatch.setattr(
        "devpilot.api.build_workflow",
        lambda cfg, project_id="default": build_workflow(cfg, Empty(), project_id),
    )
    with TestClient(create_app(p14_settings)) as client:
        for stream in (False, True):
            response = client.post(
                "/devpilot/tasks",
                json=dict(user_id="empty", message="项目文档中的未知策略？", stream=stream),
            )
            assert response.status_code == 200
            result = sse_events(response.text)[-1]["result"] if stream else response.json()
            assert result["status"] == "COMPLETED" and result["outcome"] == "insufficient_evidence"
            assert result["task_completed"] is False


def test_failed_sse_has_error_event_persisted_error_and_redacted_logs(
    p14_settings, p14_knowledge, monkeypatch, caplog
):
    secret = "test-sensitive-value"

    class Failure(DemoModel):
        def invoke(self, messages, **kwargs):
            if self.role_name == "Reviewer":
                logging.getLogger("agno").error(
                    "password=%s Authorization=Bearer %s token=%s", secret, secret, secret
                )
                raise ValueError("password=" + secret)
            return super().invoke(messages, **kwargs)

    monkeypatch.setattr("devpilot.workflow.make_model", lambda cfg, role: Failure(role_name=role))
    monkeypatch.setattr(
        "devpilot.api.build_workflow",
        lambda cfg, project_id="default": build_workflow(cfg, p14_knowledge, project_id),
    )
    with TestClient(create_app(p14_settings)) as client:
        response = client.post(
            "/devpilot/tasks", json=dict(user_id="failed", message="文档中的策略？", stream=True)
        )
        events = sse_events(response.text)
        assert events[-1]["event_type"] == "task_failed"
        result = events[-1]["result"]
        assert (
            result["status"] == "ERROR"
            and result["outcome"] == "failed"
            and not result["task_completed"]
        )
        stored = client.get(
            f"/devpilot/tasks/{result['task_id']}", params=dict(user_id="failed")
        ).json()
        assert stored["status"] == "ERROR"
        assert any(
            event["event_type"] == "model_failed" and event["stage"] == "Reviewer"
            for event in stored["events"]
        )
        assert not any(
            event["event_type"] == "model_completed" and event["stage"] == "Reviewer"
            for event in stored["events"]
        )
        assert secret not in response.text + json.dumps(stored) + caplog.text


def test_trace_sink_rejects_unbound_or_forged_scope(p14_settings):
    from devpilot.contracts import TaskScope
    from devpilot.observability import TaskTraceEvent, TraceSink

    sink = TraceSink(p14_settings.db_file)
    scope = TaskScope(user_id="alice", project_id="default", session_id="s", task_id="t")
    event = TaskTraceEvent(
        **scope.model_dump(),
        run_id="t",
        stage="Research",
        event_type="tool_completed",
        status="succeeded",
    )
    with pytest.raises(ValueError):
        sink.record(event)
    sink.bind(scope)
    sink.record(event)
    assert sink.query(scope, "t")["events"]
    outsider = scope.model_copy(update={"user_id": "bob"})
    assert sink.query(outsider, "t") is None
    with pytest.raises(ValueError):
        sink.record(event.model_copy(update={"user_id": "bob"}))
    assert sink.query(scope, "another-task") is None


@pytest.mark.parametrize("disconnect", [False, True])
def test_real_http_sse_delivers_progress_before_run_finishes(
    p14_settings, p14_knowledge, monkeypatch, disconnect
):
    import asyncio
    import socket
    import threading
    import time

    import httpx
    import uvicorn
    from agno.agent import Agent

    release = threading.Event()
    original = Agent.arun

    async def blocked_reviewer(self, *args, **kwargs):
        if self.name == "Reviewer":
            assert await asyncio.to_thread(release.wait, 10)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(Agent, "arun", blocked_reviewer)
    monkeypatch.setattr(
        "devpilot.api.build_workflow",
        lambda cfg, project_id="default": build_workflow(cfg, p14_knowledge, project_id),
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(
        uvicorn.Config(create_app(p14_settings), log_level="critical", lifespan="off")
    )
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.01)
        assert server.started
        with httpx.Client(
            base_url=address,
            timeout=20,
            headers=synthetic_headers(server.config.app.state.auth_service, "progress"),
        ) as client:
            with client.stream(
                "POST",
                "/devpilot/tasks",
                json=dict(user_id="progress", message="项目文档的重试策略？", stream=True),
            ) as response:
                lines = response.iter_lines()
                first = next(json.loads(line[6:]) for line in lines if line.startswith("data: "))
                assert first["event_type"] == "task_started"
                pending = client.get(
                    f"/devpilot/tasks/{first['task_id']}", params=dict(user_id="progress")
                ).json()
                assert pending["status"] == "RUNNING" and not pending["task_completed"]
                if disconnect:
                    response.close()
                release.set()
                if disconnect:
                    for _ in range(200):
                        finished = client.get(
                            f"/devpilot/tasks/{first['task_id']}", params=dict(user_id="progress")
                        ).json()
                        if finished["status"] != "RUNNING":
                            break
                        time.sleep(0.01)
                    assert finished["status"] == "COMPLETED" and finished["task_completed"]
                    return
                events = [first] + [
                    json.loads(line[6:]) for line in lines if line.startswith("data: ")
                ]
                assert events[-1]["event_type"] == "task_completed"
                assert events[-1]["result"]["task_completed"]
    finally:
        release.set()
        server.should_exit = True
        thread.join(timeout=15)
        sock.close()
    assert not thread.is_alive()


def test_native_endpoint_copy_keeps_task_binding(p14_settings):
    with TestClient(create_app(p14_settings)) as client:
        result = client.post(
            "/workflows/devpilot-analysis/runs",
            data=dict(user_id="native", message="分析仓库", stream="false"),
        )
        assert result.status_code == 200
        data = result.json()
        stored = client.get(
            f"/devpilot/tasks/{data['run_id']}", params=dict(user_id="native")
        ).json()
        assert stored["content"] == data["content"]
        assert stored["events"][0]["event_type"] == "task_started"


def test_json_failure_is_bound_and_client_run_id_is_rejected(
    p14_settings, p14_knowledge, monkeypatch
):
    class Failure(DemoModel):
        def invoke(self, messages, **kwargs):
            if self.role_name == "Planner":
                return ModelResponse(role="assistant", content="invalid plan")
            return super().invoke(messages, **kwargs)

    monkeypatch.setattr("devpilot.workflow.make_model", lambda cfg, role: Failure(role_name=role))
    monkeypatch.setattr(
        "devpilot.api.build_workflow",
        lambda cfg, project_id="default": build_workflow(cfg, p14_knowledge, project_id),
    )
    with TestClient(create_app(p14_settings)) as client:
        body = dict(user_id="failed-json", message="分析仓库")
        assert client.post("/devpilot/tasks", json={**body, "run_id": "forged"}).status_code == 422
        response = client.post("/devpilot/tasks", json=body)
        assert response.status_code == 500
        failed = response.json()
        assert failed["status"] == "ERROR" and failed["outcome"] == "failed"
        assert (
            client.get(
                f"/devpilot/tasks/{failed['task_id']}", params=dict(user_id="failed-json")
            ).json()["status"]
            == "ERROR"
        )


def test_finish_is_atomic_and_terminal_events_are_unique(p14_settings, monkeypatch):
    from devpilot.contracts import TaskScope
    from devpilot.observability import TraceSink

    sink = TraceSink(p14_settings.db_file)
    scope = TaskScope(user_id="alice", project_id="default", session_id="s", task_id="atomic")
    sink.bind(scope)
    from devpilot.observability import TaskTraceEvent

    original = TaskTraceEvent.model_dump

    def failed_serialization(self, *args, **kwargs):
        if self.event_type == "task_completed":
            raise RuntimeError("Simulated terminal event write failure")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(TaskTraceEvent, "model_dump", failed_serialization)
    with pytest.raises(RuntimeError):
        sink.finish(scope, dict(outcome="completed", task_completed=True))
    assert sink.query(scope, scope.task_id)["status"] == "RUNNING"
    monkeypatch.setattr(TaskTraceEvent, "model_dump", original)
    sink.finish(scope, dict(outcome="completed", task_completed=True))
    sink.finish(scope, failed=True)
    snapshot = sink.query(scope, scope.task_id)
    assert snapshot["status"] == "COMPLETED"
    assert (
        len([event for event in snapshot["events"] if event["event_type"].startswith("task_")]) == 2
    )


def test_running_task_cannot_publish_native_success_before_terminal(p14_settings, monkeypatch):
    from types import SimpleNamespace

    from devpilot.contracts import TaskScope
    from devpilot.observability import TraceSink

    sink = TraceSink(p14_settings.db_file)
    scope = TaskScope(user_id="alice", project_id="default", session_id="s", task_id="pending")
    sink.bind(scope)
    content = dict(outcome="completed", task_completed=True)
    monkeypatch.setattr(
        sink.db,
        "get_session",
        lambda *args, **kwargs: SimpleNamespace(
            runs=[SimpleNamespace(run_id="pending", content=content)]
        ),
    )
    assert sink.result(scope)["status"] == "RUNNING"
    assert sink.result(scope)["task_completed"] is False
