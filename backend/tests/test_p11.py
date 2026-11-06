import json

import pytest
from agno.db.sqlite import SqliteDb
from auth_helpers import AuthenticatedClient as TestClient

from devpilot.config import Settings
from devpilot.contracts import MemoryCandidate, TaskScope
from devpilot.main import create_app
from devpilot.memory.store import MemoryStore
from devpilot.projects import ProjectRegistry
from devpilot.scope import ScopeService


def test_blank_project_registry_is_optional():
    cfg = Settings(_env_file=None, projects_file="")
    assert ProjectRegistry(cfg).get("default").project_id == "default"


def test_long_valid_goal_can_be_saved_without_truncation(tmp_path):
    from devpilot.history import HistoryService

    store = MemoryStore(SqliteDb(db_file=str(settings(tmp_path).db_file)))
    goal = "分析" + "x" * 6500
    history = HistoryService(store)
    history.save(scope(), goal, {"issues": []}, "long-run")
    assert history.previous(scope()).goal == goal


@pytest.mark.asyncio
async def test_deleted_preference_absent_from_actual_agent_inputs(tmp_path, monkeypatch):
    from devpilot.models import DemoModel
    from devpilot.workflow import build_workflow

    captured = []

    class RecordingModel(DemoModel):
        def invoke(self, messages, **kwargs):
            for message in messages:
                try:
                    payload = json.loads(message.content)
                except (TypeError, ValueError):
                    continue
                if isinstance(payload, dict) and "preferences" in payload:
                    captured.append(payload)
            return super().invoke(messages, **kwargs)

    cfg = settings(tmp_path)
    store = MemoryStore(SqliteDb(db_file=str(cfg.db_file)))
    item = store.upsert(scope(), candidate())
    await build_workflow(cfg).arun("分析项目问题", user_id="alice")
    store.delete(scope(), item.id)
    monkeypatch.setattr(
        "devpilot.workflow.make_model", lambda cfg, role: RecordingModel(role_name=role)
    )
    result = await build_workflow(cfg).arun("继续分析上次问题", user_id="alice")
    assert captured and all(payload["preferences"] == [] for payload in captured)
    assert all(item.id not in json.dumps(payload) for payload in captured)
    assert result.content["applied_preferences"] == []


def test_legacy_p0_completed_report_can_supply_scoped_history(tmp_path):
    from agno.run.workflow import WorkflowRunOutput
    from agno.session.workflow import WorkflowSession

    from devpilot.history import HistoryService

    cfg = settings(tmp_path)
    db = SqliteDb(db_file=str(cfg.db_file))
    run = WorkflowRunOutput(
        run_id="legacy-run",
        session_id="legacy",
        user_id="alice",
        status="COMPLETED",
        content={
            "issues": [
                {"title": "legacy title", "evidence": ["mock:issue:101"], "recommendation": "fix"}
            ],
            "trace": ["Planner", "Research", "Developer", "Reviewer"],
        },
    )
    db.upsert_session(
        WorkflowSession(
            session_id="legacy", user_id="alice", workflow_id="devpilot-analysis", runs=[run]
        )
    )
    db.upsert_run(run, session_id="legacy", user_id="alice")
    history = HistoryService(MemoryStore(db))
    assert history.resolve_goal(scope(), "继续分析上次问题").continuation_of == "legacy-run"
    assert history.resolve_goal(scope("bob"), "继续分析上次问题").needs_clarification
    assert history.resolve_goal(scope(project="other"), "继续分析上次问题").needs_clarification


def test_native_authenticated_implicit_subject_can_continue(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        first = client.post(
            "/workflows/devpilot-analysis/runs",
            data={"message": "记住报告使用 Markdown", "stream": "false"},
        )
        assert first.status_code == 200
        second = client.post(
            "/workflows/devpilot-analysis/runs",
            data={
                "message": "记住报告使用 JSON",
                "stream": "false",
                "session_id": first.json()["session_id"],
            },
        )
        assert second.status_code == 200, second.text


def test_native_rejects_reserved_runtime_parameters(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        result = client.post(
            "/workflows/devpilot-analysis/runs",
            data={
                "message": "记住报告使用 Markdown",
                "user_id": "alice",
                "stream": "false",
                "run_id": "forged",
                "session_state": '{"current_user_id":"bob"}',
            },
        )
        assert result.status_code == 200, result.text
        assert result.json()["run_id"] != "forged"


def test_legacy_unicode_session_and_continuation_intent(tmp_path):
    from devpilot.history import HistoryService
    from devpilot.workflow import scoped_session

    cfg = settings(tmp_path)
    db = SqliteDb(db_file=str(cfg.db_file))
    bound = ScopeService(db, ProjectRegistry(cfg)).bind("用户", "default", "会话")
    assert bound.session_id == "dp-" + scoped_session("用户", "会话")
    resolved = HistoryService(MemoryStore(db)).resolve_goal(
        scope(), "分析重试机制如何在失败后继续执行"
    )
    assert resolved.needs_clarification is False


@pytest.mark.parametrize(
    "message",
    [
        '记住 {"password":"fake-secret"}，报告使用 Markdown',
        "API Key 是 fake-secret",
        "密码为 fake-secret",
    ],
)
def test_sensitive_serialized_fields(message):
    from devpilot.memory.policies import reject_sensitive

    with pytest.raises(ValueError):
        reject_sensitive(message)


@pytest.mark.asyncio
async def test_client_cannot_choose_task_id(tmp_path):
    from devpilot.workflow import build_workflow

    result = await build_workflow(settings(tmp_path)).arun(
        "analyze", user_id="alice", run_id="chosen-by-client"
    )
    assert result.run_id != "chosen-by-client"


def test_continuation_retains_new_constraints_and_never_replays_old_titles(tmp_path):
    from devpilot.history import HistoryService

    store = MemoryStore(SqliteDb(db_file=str(settings(tmp_path).db_file)))
    history = HistoryService(store)
    item = store.upsert(scope(), candidate())
    history.save(
        scope(),
        "报告使用 Markdown 并分析",
        {"issues": [{"title": "按 Markdown 排版的旧问题", "evidence": ["mock:issue:101"]}]},
        "old-run",
    )
    store.delete(scope(), item.id)
    resolved = history.resolve_goal(scope(), "继续分析上次问题，这次只关注事务")
    assert "只关注事务" in resolved.goal
    assert "Markdown" not in resolved.goal
    assert "mock:issue:101" in resolved.goal


@pytest.mark.asyncio
async def test_sensitive_task_never_persisted(tmp_path):
    from devpilot.workflow import build_workflow

    cfg = settings(tmp_path)
    with pytest.raises(ValueError, match="sensitive"):
        await build_workflow(cfg).arun(
            "记住 MODEL_API_KEY=example-secret", user_id="sensitive-test", session_id="secret"
        )
    assert SqliteDb(db_file=str(cfg.db_file)).get_sessions(user_id="sensitive-test") == []


@pytest.mark.asyncio
async def test_execution_failure_saved_as_failed_episode(tmp_path, monkeypatch):
    from devpilot.workflow import build_workflow

    def broken(*args):
        raise RuntimeError("simulated model unavailable")

    monkeypatch.setattr("devpilot.workflow.make_model", broken)
    cfg = settings(tmp_path)
    with pytest.raises(RuntimeError):
        await build_workflow(cfg).arun("analyze", user_id="failure-user", session_id="failure")
    records = MemoryStore(SqliteDb(db_file=str(cfg.db_file))).list(
        scope("failure-user"), "task_episode"
    )
    assert records and '"failed"' in records[0].value


def settings(tmp_path):
    return Settings(_env_file=None, database_url="sqlite:///" + (tmp_path / "state.db").as_posix())


def scope(user="alice", project="default"):
    return TaskScope(user_id=user, project_id=project, session_id="session", task_id="task")


def candidate(value="Markdown", kind="user_preference", key="output_format"):
    return MemoryCandidate(
        kind=kind,
        key=key,
        value=value,
        scope="user" if kind == "user_preference" else "project",
        source_type="user_explicit",
        source_ref="turn",
        source_quote=f"报告使用 {value}",
    )


def test_scope_and_memory_persistence_isolation_update_delete(tmp_path):
    cfg = settings(tmp_path)
    db = SqliteDb(db_file=str(cfg.db_file))
    registry = ProjectRegistry(cfg)
    svc = ScopeService(db, registry)
    a = svc.bind("alice", "default", "same")
    assert a.session_id == svc.bind("alice", "default", "same").session_id
    with pytest.raises(ValueError):
        svc.bind("bob", "default", a.session_id)
    store = MemoryStore(db)
    item = store.upsert(scope(), candidate())
    assert MemoryStore(SqliteDb(db_file=str(cfg.db_file))).list(scope())[0].value == "Markdown"
    assert store.list(scope("bob")) == []
    assert store.list(scope(project="other"))[0].id == item.id
    project = store.upsert(scope(), candidate("FastAPI", "project_fact", "framework"))
    assert project.id not in {x.id for x in store.list(scope(project="other"))}
    updated = store.upsert(scope(), candidate("JSON"))
    assert updated.id == item.id and updated.version == 2
    assert not store.delete(scope("bob"), item.id)
    assert store.delete(scope(), item.id)
    assert item.id not in {x.id for x in store.list(scope())}


def test_native_management_cannot_bypass_policy(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        for path in ("/memories", "/sessions", "/traces"):
            assert client.get(path).status_code == 404
            assert client.delete(path).status_code == 404


def test_memory_api_capture_update_delete_and_no_history_resurrection(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        payload = {
            "user_id": "alice",
            "project_id": "default",
            "message": "我负责 Python 后端，项目使用 FastAPI，报告使用 Markdown",
        }
        response = client.post("/devpilot/memories/capture", json=payload)
        assert response.status_code == 200, response.text
        records = response.json()["memories"]
        assert {x["key"] for x in records} >= {"language", "framework", "output_format"}
        query = {"user_id": "alice", "project_id": "default"}
        fmt = next(x for x in records if x["key"] == "output_format")
        assert (
            client.delete(
                f"/devpilot/memories/{fmt['id']}", params={**query, "user_id": "bob"}
            ).status_code
            == 404
        )
        changed = client.patch(f"/devpilot/memories/{fmt['id']}", json={**query, "value": "JSON"})
        assert changed.status_code == 200 and changed.json()["value"] == "JSON"
        assert client.delete(f"/devpilot/memories/{fmt['id']}", params=query).status_code == 200
        assert fmt["id"] not in {
            x["id"] for x in client.get("/devpilot/memories", params=query).json()["memories"]
        }
        assert (
            client.post(
                "/devpilot/memories/capture",
                json={**payload, "message": "你好，请帮我解决今天的报错"},
            ).json()["memories"]
            == []
        )


@pytest.mark.asyncio
async def test_capture_rejects_secrets_before_model(tmp_path):
    from devpilot.memory.service import MemoryService

    svc = MemoryService(settings(tmp_path))
    with pytest.raises(ValueError, match="sensitive"):
        await svc.capture_explicit(scope(), "记住 MODEL_API_KEY=not-a-real-secret")


@pytest.mark.asyncio
async def test_cross_session_goal_and_deletion(tmp_path):
    from devpilot.workflow import build_workflow

    cfg = settings(tmp_path)
    store = MemoryStore(SqliteDb(db_file=str(cfg.db_file)))
    item = store.upsert(scope(), candidate())
    first = await build_workflow(cfg).arun(
        "分析重试与事务问题", user_id="alice", session_id="first"
    )
    second = await build_workflow(cfg).arun(
        "继续分析上次的项目问题", user_id="alice", session_id="new"
    )
    assert second.content["continuation_of"] == first.run_id
    assert item.id in second.content["memory_refs"]
    store.delete(scope(), item.id)
    third = await build_workflow(cfg).arun(
        "继续分析上次的项目问题", user_id="alice", session_id="third"
    )
    assert item.id not in third.content["memory_refs"]
    missing = await build_workflow(cfg).arun("继续分析上次的项目问题", user_id="bob")
    assert missing.content["outcome"] == "needs_clarification"


@pytest.mark.asyncio
async def test_two_projects_same_session_and_legacy_boundaries(tmp_path):
    import json

    from devpilot.workflow import build_workflow

    cfg = settings(tmp_path)
    registry_file = tmp_path / "projects.json"
    registry_file.write_text(
        json.dumps(
            [
                {
                    "project_id": "other",
                    "workspace_root": str(cfg.workspace_root),
                    "knowledge_dir": str(cfg.knowledge_dir),
                    "vector_dir": str(tmp_path / "other-vectors"),
                }
            ]
        )
    )
    cfg = cfg.model_copy(update={"projects_file": registry_file})
    svc = ScopeService(SqliteDb(db_file=str(cfg.db_file)), ProjectRegistry(cfg))
    assert (
        svc.bind("alice", "default", "same").session_id
        != svc.bind("alice", "other", "same").session_id
    )
    first = await build_workflow(cfg).arun("分析项目数据库问题", user_id="alice", session_id="same")
    missing = await build_workflow(cfg, project_id="other").arun(
        "继续分析上次的项目问题", user_id="alice", session_id="same"
    )
    assert missing.content["outcome"] == "needs_clarification"
    with pytest.raises(ValueError):
        await build_workflow(cfg, project_id="other").arun(
            "analyze", user_id="alice", session_id=first.session_id
        )


@pytest.mark.asyncio
async def test_failed_episode_not_used_as_success(tmp_path):
    from devpilot.history import HistoryService

    history = HistoryService(MemoryStore(SqliteDb(db_file=str(settings(tmp_path).db_file))))
    history.save(scope(), "failed goal", {"issues": []}, "failed-run", outcome="failed")
    assert history.previous(scope()) is None


def test_bypass_endpoints_and_task_scope_errors(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        for path in ("/memories", "/sessions/x", "/traces/x", "/workflows/devpilot-analysis/runs"):
            assert client.get(path).status_code == 404
        assert client.post("/memories", json={"memory": "bypass"}).status_code == 404
        assert (
            client.post(
                "/devpilot/tasks",
                json={"user_id": "alice", "project_id": "unknown", "message": "analyze"},
            ).status_code
            == 404
        )
