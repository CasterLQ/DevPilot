import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_product_api import product as product

from devpilot.main import create_app

SERVER = "project-readonly"
TOOLS = {
    "get_project_summary",
    "list_project_files",
    "read_project_file",
    "search_project_files",
    "github_recent_commits",
    "github_open_issues",
}


def get(e, path="servers", user="alice", **params):
    return e.client.get(
        "/devpilot/mcp/" + path, headers=e.headers[user], params={"project_id": "default", **params}
    )


def check(e, user="alice", **body):
    return e.client.post(
        f"/devpilot/mcp/servers/{SERVER}/check",
        headers=e.headers[user],
        json={"project_id": "default", **body},
    )


def test_real_stdio_discovery_check_and_persistent_safe_inventory(product):
    e = product
    e.settings.workspace_root.mkdir(parents=True, exist_ok=True)
    (e.settings.workspace_root / "guide.md").write_text(
        "Synthetic local workspace", encoding="utf-8"
    )
    servers = get(e)
    assert servers.status_code == 200
    assert servers.json()["servers"][0]["server_id"] == SERVER
    assert servers.json()["servers"][0]["last_check"] is None
    discovery = get(e, f"servers/{SERVER}/tools")
    assert discovery.status_code == 200, discovery.text
    tools = discovery.json()["tools"]
    assert {tool["name"] for tool in tools} == TOOLS
    assert all(tool["read_only"] for tool in tools)
    assert all(
        not tool["configured_available"] for tool in tools if tool["name"].startswith("github_")
    )
    assert (
        next(tool for tool in tools if tool["name"] == "read_project_file")["input_schema"][
            "properties"
        ]["path"]["type"]
        == "string"
    )
    checked = check(e)
    assert checked.status_code == 200 and checked.json()["status"] == "ok"
    assert checked.json()["tool_count"] == 6
    assert get(e, user="bob").json()["servers"][0]["last_check"] is None
    assert get(e, project_id="other").json()["servers"][0]["last_check"] is None
    with TestClient(create_app(e.settings)) as fresh:
        persisted = fresh.get(
            "/devpilot/mcp/servers?project_id=default", headers=e.headers["alice"]
        ).json()
        assert persisted["servers"][0]["last_check"]["check_id"] == checked.json()["check_id"]
    for text in (discovery.text, checked.text, servers.text):
        assert str(e.settings.workspace_root) not in text
        assert "synthetic-model-secret-do-not-show" not in text
        assert '"command"' not in text and '"env"' not in text and '"args"' not in text
    if path := os.environ.get("DEVPILOT_MCP_EVIDENCE"):
        Path(path).write_text(
            json.dumps(
                {
                    "mode": "isolated real ASGI app, real local stdio discovery, persistent SQLite checks",
                    "paid_model_calls": 0,
                    "real_external_writes": 0,
                    "servers": servers.json(),
                    "tools": discovery.json(),
                    "check": checked.json(),
                    "restarted_inventory": persisted,
                    "p3_quality_status": "not_passed",
                    "browser_acceptance": "pending frontend conversation",
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


def test_roles_invalid_server_and_no_arbitrary_tool_or_config_input(product):
    e = product
    e.auth.set_roles("bob", "default", ["viewer"])
    assert get(e, user="bob").status_code == 200
    assert check(e, user="bob").status_code == 403
    assert get(e, user="approver").status_code == 403
    assert get(e, project_id="unknown").status_code == 404
    assert get(e, "servers/untrusted/tools").status_code == 404
    assert e.client.get("/devpilot/mcp/servers?project_id=default").status_code == 401
    for body in (
        {"url": "https://untrusted.invalid"},
        {"command": "arbitrary.exe"},
        {"tool": "dispatch_github_issue"},
        {"user_id": "bob"},
    ):
        assert check(e, **body).status_code in {403, 422}
    assert (
        e.client.post(
            f"/devpilot/mcp/servers/{SERVER}/call",
            headers=e.headers["alice"],
            json={"project_id": "default"},
        ).status_code
        == 404
    )


@pytest.mark.parametrize("mode", ["timeout", "error", "unknown_tool"])
def test_bounded_failures_are_safe_persistent_and_close_context(product, monkeypatch, mode):
    from devpilot.mcp_management import MCPManagement

    e = product
    closed = []

    @asynccontextmanager
    async def controlled(*args, **kwargs):
        assert kwargs.get("token", "") == ""
        try:
            if mode == "timeout":
                await asyncio.sleep(10)
            elif mode == "error":
                raise RuntimeError("synthetic-private-process-environment")
            yield SimpleNamespace(
                functions={"dispatch_github_issue": SimpleNamespace(parameters={})}
            )
        finally:
            closed.append(True)

    monkeypatch.setattr("devpilot.mcp_management.project_mcp", controlled)
    monkeypatch.setattr(MCPManagement, "discovery_timeout", 0.02)
    result = check(e)
    assert result.status_code == 200
    assert result.json()["status"] == ("timeout" if mode == "timeout" else "unavailable")
    assert closed == [True] and "synthetic-private" not in result.text
    assert get(e).json()["servers"][0]["last_check"]["status"] == result.json()["status"]
    assert get(e, f"servers/{SERVER}/tools").status_code == 503


def test_revoked_identity_after_discovery_is_not_returned_or_saved(product, monkeypatch):
    from devpilot.mcp_client import project_mcp

    e = product

    @asynccontextmanager
    async def revoked(*args, **kwargs):
        async with project_mcp(*args, **kwargs) as tools:
            e.auth.set_roles("alice", "default", [])
            yield tools

    monkeypatch.setattr("devpilot.mcp_management.project_mcp", revoked)
    assert check(e).status_code == 404
    e.auth.set_roles("alice", "default", ["developer"])
    assert get(e).json()["servers"][0]["last_check"] is None


def test_call_history_filters_before_count_pages_and_omits_private_payloads(product):
    e = product
    own = e.seed("own")
    foreign = e.seed("foreign", user="bob")
    other = e.seed("other-project", project_id="other")
    for scope in (own, foreign, other):
        e.sink.emit(
            scope,
            "Research",
            "tool_started",
            summary={"tool": "read_project_file", "transport": "mcp", "server_id": SERVER},
        )
        e.sink.emit(
            scope,
            "Research",
            "tool_completed",
            duration_ms=12,
            source_refs=["synthetic-private-source"],
            summary={
                "tool": "read_project_file",
                "transport": "mcp",
                "server_id": SERVER,
                "arguments": "synthetic-private-input",
                "result": "synthetic-private-result",
            },
        )
    e.sink.emit(
        own, "Research", "tool_failed", duration_ms=4, summary={"tool": "search_project_files"}
    )
    e.sink.emit(own, "Research", "tool_completed", summary={"tool": "search_project_knowledge"})
    e.sink.emit(own, "Research", "tool_completed", summary={"tool": "dispatch_github_issue"})
    e.sink.emit(
        own,
        "Research",
        "tool_completed",
        summary={"tool": "read_project_file", "transport": "internal", "server_id": "other-server"},
    )
    with e.sink.connect() as conn:
        conn.execute(
            "UPDATE dp_trace_events SET event=json_set(event,'$.timestamp',500) WHERE task_id='own'"
        )
    page = get(e, "calls", limit=1).json()
    assert page["total"] == 2 and len(page["items"]) == 1
    later = get(e, "calls", limit=1, offset=1).json()
    assert later["items"][0]["event_id"] != page["items"][0]["event_id"]
    assert page["items"][0]["event_id"] > later["items"][0]["event_id"]
    all_calls = get(e, "calls").json()
    assert {item["attribution"] for item in all_calls["items"]} == {
        "recorded_mcp",
        "legacy_tool_name",
    }
    assert {item["status"] for item in all_calls["items"]} == {"succeeded", "failed"}
    assert "synthetic-private" not in json.dumps(all_calls)
    assert get(e, "calls", tool="search_project_files").json()["total"] == 1
    assert get(e, "calls", task_id="own").json()["total"] == 2
    assert get(e, "calls", task_id="foreign").json()["total"] == 0
    assert get(e, "calls", offset=20).json()["items"] == []
    e.auth.set_roles("alice", "default", [])
    assert get(e, "calls").status_code == 404


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"offset": -1}, {"tool": "dispatch_github_issue"}, {"server_id": "writer"}],
)
def test_call_parameters_reject_invalid_or_non_readonly_tools(product, params):
    assert get(product, "calls", **params).status_code in {404, 422}


def test_real_workflow_mcp_events_have_explicit_origin(product):
    e = product
    e.settings.workspace_root.mkdir(parents=True, exist_ok=True)
    (e.settings.workspace_root / "repo.json").write_text(
        json.dumps(
            {
                "mode": "mock",
                "repository": "synthetic/demo",
                "commits": [],
                "issues": [],
            }
        ),
        encoding="utf-8",
    )
    (e.settings.workspace_root / "guide.md").write_text(
        "retry maximum three times", encoding="utf-8"
    )
    result = e.client.post(
        "/devpilot/tasks",
        headers=e.headers["alice"],
        json={"project_id": "default", "message": "分析仓库"},
    )
    assert result.status_code == 200
    calls = get(e, "calls", task_id=result.json()["task_id"]).json()
    assert calls["total"] >= 3
    assert all(item["attribution"] == "recorded_mcp" for item in calls["items"])
    assert {item["tool"] for item in calls["items"]} >= {
        "get_project_summary",
        "read_project_file",
        "search_project_files",
    }


def test_call_history_keeps_valid_attempts_and_rejects_mismatched_bindings(product):
    e = product
    scope = e.seed("attempts")
    e.sink.emit(
        scope,
        "Research",
        "tool_completed",
        summary={"tool": "get_project_summary", "transport": "mcp", "server_id": SERVER},
    )
    with e.sink.connect() as conn:
        original = json.loads(
            conn.execute(
                "SELECT event FROM dp_trace_events WHERE task_id=? AND json_extract(event,'$.event_type')='tool_completed'",
                (scope.task_id,),
            ).fetchone()[0]
        )
        conn.execute(
            "INSERT INTO dp_task_runs VALUES (?,?,?,?,?,?)",
            (
                scope.task_id,
                2,
                "devpilot-analysis",
                "attempt-session-2",
                "attempt-run-2",
                "analysis",
            ),
        )
        for field, value in (
            ("run_id", "unknown-run"),
            ("session_id", "wrong-session"),
            ("workflow_id", "wrong-workflow"),
            ("attempt_no", 999),
        ):
            broken = {**original, field: value, "event_id": "bad-" + field}
            conn.execute(
                "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
                (broken["event_id"], scope.task_id, json.dumps(broken)),
            )
    e.sink.emit(
        scope,
        "Research",
        "tool_failed",
        summary={"tool": "get_project_summary", "transport": "mcp", "server_id": SERVER},
    )
    page = get(e, "calls", task_id=scope.task_id).json()
    assert page["total"] == 2
    assert {item["attempt_no"] for item in page["items"]} == {1, 2}
    assert all(not item["event_id"].startswith("bad-") for item in page["items"])


@pytest.mark.parametrize("shape", ["invalid", "oversized"])
def test_bad_discovery_schemas_are_safely_rejected(product, monkeypatch, shape):
    e = product
    parameters = (
        {"type": "not-a-jsonschema-type"}
        if shape == "invalid"
        else {"type": "object", "description": "x" * 70000}
    )

    @asynccontextmanager
    async def malformed(*args, **kwargs):
        yield SimpleNamespace(
            functions={
                name: SimpleNamespace(description="", parameters=parameters) for name in TOOLS
            }
        )

    monkeypatch.setattr("devpilot.mcp_management.project_mcp", malformed)
    response = check(e)
    assert response.status_code == 200
    assert (
        response.json()["status"] == "unavailable"
        and response.json()["error_code"] == "discovery_failed"
    )
    assert response.json()["tool_count"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["timeout", "exception"])
async def test_partial_mcp_entry_always_exits_entered_transport(tmp_path, monkeypatch, failure):
    from agno.tools.mcp import MCPTools

    from devpilot.mcp_client import project_mcp

    lifecycle = []

    class Transport:
        async def __aenter__(self):
            lifecycle.append("entered")
            return self

        async def __aexit__(self, *args):
            lifecycle.append("exited")

    async def initialize(self):
        if failure == "timeout":
            await asyncio.sleep(10)
        raise RuntimeError("synthetic initialize failure")

    monkeypatch.setattr("agno.tools.mcp.mcp._build_fastmcp_client", lambda *a: Transport())
    monkeypatch.setattr(MCPTools, "initialize", initialize)
    expected = TimeoutError if failure == "timeout" else RuntimeError
    with pytest.raises(expected):
        async with asyncio.timeout(0.03):
            async with project_mcp(tmp_path):
                pytest.fail("Initialization must not complete")
    assert lifecycle == ["entered", "exited"]


@pytest.mark.asyncio
async def test_real_stdio_transport_closed_if_tool_discovery_is_cancelled(tmp_path, monkeypatch):
    import agno.tools.mcp.mcp as mcp_module
    from agno.tools.mcp import MCPTools

    from devpilot.mcp_client import project_mcp

    clients = []
    initialized = asyncio.Event()
    original = mcp_module._build_fastmcp_client

    def tracked(*args):
        client = original(*args)
        clients.append(client)
        return client

    async def delayed(self):
        initialized.set()
        await asyncio.sleep(30)

    monkeypatch.setattr(mcp_module, "_build_fastmcp_client", tracked)
    monkeypatch.setattr(MCPTools, "initialize", delayed)
    try:
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(5):
                async with project_mcp(tmp_path):
                    pytest.fail("Discovery must not complete")
        assert initialized.is_set(), "The actual stdio transport must have connected"
        assert clients and all(not client.is_connected() for client in clients)
    finally:
        # Make a failing regression safe as well as a passing run.
        for client in clients:
            if client.is_connected():
                await client.__aexit__(None, None, None)
