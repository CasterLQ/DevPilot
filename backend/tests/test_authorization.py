import sqlite3

import pytest


def configured(tmp_path):
    from devpilot.auth.policy import Policy
    from devpilot.auth.service import AuthService

    auth = AuthService(tmp_path / "auth.db")
    auth.create_user("alice")
    return auth, Policy(auth), auth.authenticate(auth.issue_token("alice"))


def test_explicit_roles_owner_scope_and_missing_project(tmp_path):
    from devpilot.auth.contracts import AuthorizationError

    auth, policy, principal = configured(tmp_path)
    with pytest.raises(AuthorizationError) as exc:
        policy.authorize(principal, "project", "tasks.read")
    assert exc.value.status_code == 404
    auth.set_roles("alice", "project", ["viewer"])
    policy.authorize(principal, "project", "tasks.read", owner_id="alice")
    for permission in ["tasks.run", "memories.write", "actions.propose", "approvals.decide"]:
        with pytest.raises(AuthorizationError):
            policy.authorize(principal, "project", permission)
    with pytest.raises(AuthorizationError) as exc:
        policy.authorize(principal, "project", "tasks.read", owner_id="bob")
    assert exc.value.status_code == 404
    auth.set_roles("alice", "project", ["developer"])
    policy.authorize(principal, "project", "tasks.run")
    policy.authorize(principal, "project", "actions.propose")
    with pytest.raises(AuthorizationError):
        policy.authorize(principal, "project", "approvals.decide")


def test_approver_preview_does_not_grant_private_data_and_revoke_is_live(tmp_path):
    from devpilot.auth.contracts import AuthenticationError, AuthorizationError

    auth, policy, principal = configured(tmp_path)
    auth.set_roles("alice", "project", ["approver"])
    version = auth.authorization_version("project")
    policy.authorize(principal, "project", "actions.read", owner_id="bob")
    policy.authorize(principal, "project", "approvals.decide", owner_id="bob")
    for permission in ["tasks.read", "memories.read", "tasks.run"]:
        with pytest.raises(AuthorizationError):
            policy.authorize(principal, "project", permission, owner_id="bob")
    auth.set_roles("alice", "project", [])
    assert auth.authorization_version("project") > version
    with pytest.raises(AuthorizationError):
        policy.authorize(principal, "project", "approvals.decide")
    auth.set_roles("alice", "project", ["developer"])
    auth.set_active("alice", False)
    with pytest.raises(AuthenticationError):
        policy.authorize(principal, "project", "tasks.run")


def test_shared_transaction_and_unknown_permission_fail_closed(tmp_path):
    from devpilot.auth.contracts import AuthorizationError

    auth, policy, principal = configured(tmp_path)
    auth.set_roles("alice", "project", ["developer"])
    with sqlite3.connect(auth.path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        policy.authorize(principal, "project", "tasks.run", conn=conn)
        assert auth.authorization_version("project", conn=conn) > 0
        conn.execute("DELETE FROM dp_auth_roles WHERE user_id='alice'")
        with pytest.raises(AuthorizationError):
            policy.authorize(principal, "project", "tasks.run", conn=conn)
    with pytest.raises(ValueError):
        auth.set_roles("alice", "project", ["admin"])
    with pytest.raises(AuthorizationError):
        policy.authorize(principal, "project", "arbitrary.permission")


@pytest.mark.asyncio
async def test_revoked_role_blocks_next_actual_workflow_tool(tmp_path, monkeypatch):
    from devpilot.auth.contracts import current_principal
    from devpilot.auth.service import AuthService
    from devpilot.config import Settings
    from devpilot.memory.service import MemoryService
    from devpilot.observability import TraceSink
    from devpilot.workflow import build_workflow

    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "tool-auth.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    auth = AuthService(cfg.db_file)
    auth.create_user("alice")
    auth.set_roles("alice", "default", ["developer"])
    principal = auth.authenticate(auth.issue_token("alice"))
    captured = []

    async def recall(self, *args, **kwargs):
        captured.append("recall")
        auth.set_roles("alice", "default", [])
        return []

    monkeypatch.setattr(MemoryService, "recall", recall)
    context = current_principal.set(principal)
    try:
        with pytest.raises(Exception):
            await build_workflow(cfg).arun("分析项目问题", user_id="alice")
    finally:
        current_principal.reset(context)
    assert captured == ["recall"]
    sink = TraceSink(cfg.db_file)
    with sink.connect() as conn:
        import json

        events = [json.loads(row[0]) for row in conn.execute("SELECT event FROM dp_trace_events")]
    started = [
        event["summary"]["tool"] for event in events if event["event_type"] == "tool_started"
    ]
    assert started == ["recall_memory"]
    assert any(event["event_type"] == "task_failed" for event in events)
