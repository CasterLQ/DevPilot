"""Browser-test host only: real DevPilot app, isolated data, explicitly Mock model.

No production source changes. Fixture controls are authenticated and exist only here.
"""
import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend" / "src"))
from devpilot.auth.service import AuthService
from devpilot.config import Settings
from devpilot.contracts import TaskScope
from devpilot.main import create_app
from devpilot.knowledge import ProjectKnowledge
from devpilot.observability import TraceSink
from devpilot.projects import ProjectRegistry
from devpilot.scope import ScopeService
from agno.run.workflow import WorkflowRunOutput
from agno.session.workflow import WorkflowSession
from fastapi import HTTPException, Request
from governance import GovernanceFixture

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, required=True)
args = parser.parse_args()
state = Path(os.environ["DEVPILOT_E2E_STATE"])
state.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory(prefix="devpilot-b2-") as temp:
    root = Path(temp)
    for name in ("workspace", "knowledge", "vectors", "other-workspace", "other-knowledge", "other-vectors", "gov-workspace", "gov-knowledge", "gov-vectors"):
        (root / name).mkdir()
    (root / "workspace" / "README.md").write_text("Read-only browser integration fixture.", encoding="utf-8")
    shutil.copyfile(Path(__file__).resolve().parents[3] / "backend/data/workspace/repo.json", root / "workspace/repo.json")
    (root / "knowledge" / "retry.md").write_text("# 项目请求重试规范\n请求超时最多重试三次，使用有界退避。只读分析需要引用项目资料，缺乏证据时说明限制。", encoding="utf-8")
    projects = root / "projects.json"
    projects.write_text(json.dumps([
        {"project_id": "other", "workspace_root": str(root / "other-workspace"), "knowledge_dir": str(root / "other-knowledge"), "vector_dir": str(root / "other-vectors")},
        {"project_id": "governance", "workspace_root": str(root / "gov-workspace"), "knowledge_dir": str(root / "gov-knowledge"), "vector_dir": str(root / "gov-vectors"), "github_repository": "test-org/demo"},
    ]), encoding="utf-8")
    cfg = Settings(_env_file=None, model_provider="mock", model_api_key="", github_token="", github_write_token="", github_repository="", database_url="sqlite:///" + (root / "test.db").as_posix(), workspace_root=root / "workspace", knowledge_dir=root / "knowledge", vector_dir=root / "vectors", projects_file=projects)
    ProjectKnowledge(cfg.knowledge_dir, cfg.vector_dir).reindex()
    auth = AuthService(cfg.db_file)
    credentials = {}
    for user in ("b2-alice", "b2-bob", "b2-expiring", "b2-role-task", "b2-role-list", "b2-role-detail", "b2-task-browser", "b2-task-denied", "analytics-alice", "analytics-denied"):
        auth.create_user(user)
        auth.set_roles(user, "default", ["developer"])
        auth.set_roles(user, "other", ["developer"])
        credentials[user] = auth.issue_token(user, ttl_seconds=3600)
    for user in ("b2-mcp-alice", "b2-mcp-bob", "b2-mcp-viewer", "b2-mcp-history", "b2-mcp-failure"):
        auth.create_user(user)
        role = "viewer" if user == "b2-mcp-viewer" else "developer"
        auth.set_roles(user, "default", [role])
        auth.set_roles(user, "other", [role])
        credentials[user] = auth.issue_token(user, ttl_seconds=3600)
    for user in ("resource-alice", "resource-bob", "resource-viewer", "resource-denied"):
        auth.create_user(user)
        role = "viewer" if user == "resource-viewer" else "developer"
        for project in ("default", "other"):
            auth.set_roles(user, project, [role])
        credentials[user] = auth.issue_token(user, ttl_seconds=3600)
    for user in ("b2-proposal-alice", "b2-proposal-bob"):
        auth.create_user(user)
        auth.set_roles(user, "governance", ["approver"] if user == "b2-proposal-bob" else ["developer"])
        credentials[user] = auth.issue_token(user, ttl_seconds=3600)
    manifest = state / "credentials.json"
    manifest.write_text(json.dumps(credentials), encoding="utf-8")
    governance = GovernanceFixture(cfg, auth, credentials["b2-proposal-alice"])
    with patch("devpilot.governance.api.RecoveryService", return_value=governance.recovery):
        app = create_app(cfg)
    governance.register(app)
    sink = TraceSink(cfg.db_file)
    scopes = ScopeService(sink.db, ProjectRegistry(cfg))
    background = set()
    manual_completions = {}

    @app.post("/devpilot/proposal-fixtures/role")
    def fixture_proposal_role(request: Request):
        """Scope changes for the isolated proposal browser acceptance only."""
        if request.state.principal.user_id != "b2-proposal-alice":
            raise HTTPException(403, "Fixture unavailable")
        role = request.query_params.get("role")
        if role not in {"none", "viewer", "developer"}:
            raise HTTPException(422, "Invalid fixture role")
        auth.set_roles(request.state.principal.user_id, "governance", [] if role == "none" else [role])
        return {"test_mode": "proposal_role_change"}

    @app.post("/devpilot/proposal-fixtures/source")
    def fixture_proposal_source(request: Request):
        """Synthetic completed report for real governance creation, no external writes."""
        user = request.state.principal.user_id
        if user != "b2-proposal-alice":
            raise HTTPException(403, "Fixture unavailable")
        task_id = "proposal-source-" + uuid4().hex
        scope = TaskScope(user_id=user, project_id="governance", session_id=task_id, task_id=task_id)
        sink.bind(scope, native_run_id=task_id, workflow_id="devpilot-analysis")
        evidence = "knowledge:governance:guide:v1"
        report = {
            "goal": "Synthetic governance report", "outcome": "completed", "task_completed": True,
            "route": "repo_analysis", "repository_mode": "github", "repository": "test-org/demo",
            "task_id": task_id, "project_id": "governance", "review_rounds": 1,
            "issues": [{"title": "Retry policy missing", "recommendation": "Add bounded retries.\n" + "Synthetic detail line.\n" * 50, "evidence": [evidence]}],
            "evidence_catalog": {evidence: {"source": "guide.md"}}, "documents": [], "commits": [],
        }
        sink.db.upsert_session(WorkflowSession(session_id=task_id, user_id=user, workflow_id="devpilot-analysis"))
        sink.db.upsert_run(WorkflowRunOutput(run_id=task_id, session_id=task_id, user_id=user, workflow_id="devpilot-analysis", status="COMPLETED", content=report, input="Synthetic proposal fixture"), session_id=task_id, user_id=user)
        sink.finish(scope, report)
        return {"task_id": task_id, "project_id": "governance", "test_mode": "synthetic_governance_source"}
    original_mcp_tools = app.state.mcp_management._tools
    original_mcp_timeout = app.state.mcp_management.discovery_timeout

    @app.post("/devpilot/mcp-fixtures/mode")
    def fixture_mcp_mode(request: Request):
        """Test host fault injection, never registered in the product app."""
        if request.state.principal.user_id != "b2-mcp-failure":
            raise HTTPException(403, "Fixture unavailable")
        mode = request.query_params.get("mode", "normal")
        if mode not in {"normal", "timeout", "error"}:
            raise HTTPException(422, "Invalid fixture mode")
        manager = app.state.mcp_management
        manager.discovery_timeout = 0 if mode == "timeout" else original_mcp_timeout
        def invalid_discovery(*args):
            raise ValueError("synthetic-private-discovery-failure")
        manager._tools = invalid_discovery if mode == "error" else original_mcp_tools
        return {"test_mode": mode}

    @app.post("/devpilot/mcp-fixtures/history")
    def fixture_mcp_history(request: Request):
        """Finite synthetic events for pagination and legacy attribution UI."""
        user = request.state.principal.user_id
        if user != "b2-mcp-history":
            raise HTTPException(403, "Fixture unavailable")
        task_id = "mcp-fixture-" + uuid4().hex
        bound = scopes.bind(user, "default", task_id)
        scope = bound.model_copy(update={"task_id": task_id})
        sink.bind(scope, native_run_id=task_id, workflow_id="devpilot-analysis")
        content = {"outcome": "completed", "task_completed": True, "message": "Synthetic MCP history fixture"}
        sink.db.upsert_session(WorkflowSession(session_id=scope.session_id, user_id=user, workflow_id="devpilot-analysis"))
        sink.db.upsert_run(WorkflowRunOutput(run_id=task_id, session_id=scope.session_id, user_id=user, workflow_id="devpilot-analysis", status="COMPLETED", content=content, input="Synthetic history fixture"), session_id=scope.session_id, user_id=user)
        for index in range(23):
            summary = {"tool": "read_project_file" if index % 2 == 0 else "search_project_files", "test_mode": "synthetic_history"}
            if index % 3:
                summary.update(transport="mcp", server_id="project-readonly")
            sink.emit(scope, "Fixture", "tool_completed" if index % 2 == 0 else "tool_failed", duration_ms=index + 1, summary=summary)
        sink.finish(scope, content)
        return {"task_id": task_id, "test_mode": "synthetic_history"}

    @app.post("/devpilot/b2-fixtures/history")
    def fixture_history(request: Request):
        """Finite, synthetic history for browser paging and nullable input checks."""
        user = request.state.principal.user_id
        prefix = "p41-" + uuid4().hex
        shared = None
        for index in range(43):
            multi_turn = index < 22
            client_session = prefix if multi_turn else f"{prefix}-{index}"
            bound = scopes.bind(user, "default", client_session)
            task_id = f"{prefix}-task-{index:02d}"
            scope = bound.model_copy(update={"task_id": task_id})
            sink.bind(scope, native_run_id=task_id, workflow_id="devpilot-analysis")
            title = "fixture multi-turn" if multi_turn else f"fixture page {index - 22:02d}"
            content = {
                "message": f"fixture persisted result {index:02d}",
                "outcome": "completed", "task_completed": True,
            }
            sink.db.upsert_session(WorkflowSession(
                session_id=scope.session_id, user_id=user, workflow_id="devpilot-analysis"
            ))
            sink.db.upsert_run(WorkflowRunOutput(
                run_id=task_id, session_id=scope.session_id, user_id=user,
                workflow_id="devpilot-analysis", status="COMPLETED", content=content,
                input={"internal": "fixture-only-private-context"} if index == 0 else f"fixture history prompt {index:02d}",
            ), session_id=scope.session_id, user_id=user)
            sink.emit(scope, "Fixture", "plan_selected", summary={
                "test_mode": "synthetic_history", "plan": {"reason": title},
            })
            sink.finish(scope, content)
            with sink.connect() as conn:
                conn.execute("UPDATE dp_tasks SET started_at=? WHERE task_id=?", (1000 + index, task_id))
            if index == 0:
                shared = {"session_id": scope.session_id, "first_task_id": task_id}
            elif index == 21:
                shared["last_task_id"] = task_id
        return {"test_mode": "synthetic_history", **shared}

    @app.post("/devpilot/b2-fixtures/drop-role")
    def fixture_drop_role(request: Request):
        auth.set_roles(request.state.principal.user_id, "default", [])
        return {"ok": True}

    @app.post("/devpilot/b2-fixtures/task")
    async def fixture_task(request: Request):
        principal = request.state.principal
        task_id = "b2-" + uuid4().hex
        scope = TaskScope(user_id=principal.user_id, project_id="default", session_id=task_id, task_id=task_id)
        sink.bind(scope)
        sink.emit(scope, "Fixture", "task_started", status="running", summary={"test_mode": "fixture"})
        completion = asyncio.Event() if request.query_params.get("manual") == "true" else None
        if completion is not None:
            manual_completions[task_id] = (principal.user_id, completion)

        async def finish():
            if completion is None:
                await asyncio.sleep(4)
            else:
                await completion.wait()
                manual_completions.pop(task_id, None)
            sink.emit(scope, "Fixture", "tool_completed", source_refs=["fixture:read-only"], summary={"test_mode": "fixture"})
            sink.finish(scope, {"outcome": "completed"})
        task = asyncio.create_task(finish())
        background.add(task)
        task.add_done_callback(background.discard)
        return {"task_id": task_id}

    @app.post("/devpilot/b2-fixtures/finish/{task_id}")
    async def fixture_finish(task_id: str, request: Request):
        record = manual_completions.get(task_id)
        if record is None or record[0] != request.state.principal.user_id:
            raise HTTPException(404, "Fixture not found")
        record[1].set()
        return {"ok": True}

    @app.post("/devpilot/b2-fixtures/revoke")
    async def fixture_revoke(request: Request):
        auth.revoke_token(request.state.principal.credential_id)
        return {"ok": True}

    try:
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        manifest.unlink(missing_ok=True)
