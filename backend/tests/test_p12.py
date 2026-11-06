import json

import pytest
from agno.models.message import Message

from devpilot.config import Settings
from devpilot.context.contracts import ProtectedContext
from devpilot.context.manager import ContextManager
from devpilot.context.model_guard import ContextBudgetExceeded
from devpilot.contracts import MemoryCandidate, TaskScope
from devpilot.memory.service import MemoryService
from devpilot.models import make_model


@pytest.mark.asyncio
async def test_real_adapter_rejects_before_provider_transport(tmp_path, monkeypatch):
    from agno.models.openai import OpenAIChat
    from agno.models.response import ModelResponse

    called = []

    async def provider(self, messages, **kwargs):
        called.append(messages)
        return ModelResponse(role="assistant", content="ok")

    monkeypatch.setattr(OpenAIChat, "ainvoke", provider)
    model = make_model(
        cfg(
            tmp_path,
            model_provider="openai",
            model_api_key="test-placeholder",
            context_token_budget=800,
        ),
        "Planner",
    )
    await model.ainvoke([Message(role="user", content="short")])
    with pytest.raises(ContextBudgetExceeded):
        await model.ainvoke(
            [Message(role="user", content="short")],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "large_tool",
                        "description": "long description" * 1000,
                        "parameters": {"type": "object"},
                    },
                }
            ],
        )
    assert len(called) == 1


@pytest.mark.asyncio
async def test_project_candidates_do_not_starve_user_preferences(tmp_path):
    service = MemoryService(cfg(tmp_path))
    pref = add(service, "output_format", "Markdown")
    for i in range(22):
        service.store.upsert(
            scope(),
            MemoryCandidate(
                kind="project_fact",
                key=f"framework-{i}",
                value="FastAPI",
                scope="project",
                source_type="user_explicit",
                source_ref="turn",
                source_quote="FastAPI",
            ),
        )
    result = await service.recall(scope(), "分析仓库生成报告")
    assert pref.id in {item.id for item in result}


@pytest.mark.asyncio
async def test_explicit_report_format_is_not_dropped_by_agentic_selector(tmp_path, monkeypatch):
    from agno.memory import MemoryManager

    service = MemoryService(cfg(tmp_path))
    preference = add(service, "output_format", "JSON")
    add(service, "output_format", "Markdown", user="bob")
    add(service, "hobby", "喜欢钓鱼")
    monkeypatch.setattr(MemoryManager, "search_user_memories", lambda *args, **kwargs: [])
    goal = "只根据项目文档，按我已保存的报告格式偏好解释重试规范"
    selected = await service.recall(scope(), goal)
    assert [(r.id, r.value) for r in selected] == [(preference.id, "JSON")]
    updated = add(service, "output_format", "Markdown")
    selected = await service.recall(scope(), goal)
    assert selected[0].version == updated.version and selected[0].value == "Markdown"
    service.store.delete(scope(), updated.id)
    assert await service.recall(scope(), goal) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message,expected",
    [
        ("报告使用 JSON", [("output_format", "JSON", "user")]),
        ("项目使用 Django", [("framework", "Django", "project")]),
        (
            "报告使用 Markdown，项目使用 FastAPI",
            [("output_format", "Markdown", "user"), ("framework", "FastAPI", "project")],
        ),
    ],
)
async def test_literal_declarations_survive_empty_model_extraction(
    tmp_path, monkeypatch, message, expected
):
    from agno.models.response import ModelResponse

    from devpilot.memory.policies import MemoryCapture
    from devpilot.models import DemoModel

    called = []

    class Empty(DemoModel):
        def invoke(self, messages, **kwargs):
            return ModelResponse(role="assistant", content='{"memories": []}')

    def model(settings, role):
        called.append(role)
        return Empty(role_name=role)

    monkeypatch.setattr("devpilot.memory.policies.make_model", model)
    records = await MemoryCapture(cfg(tmp_path)).extract(scope(), message)
    assert [(r.key, r.value, r.scope) for r in records] == expected
    assert all(
        r.source_quote in message and r.value.casefold() in r.source_quote.casefold()
        for r in records
    )
    assert called == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "不要报告使用 JSON",
        "如果报告使用 JSON 会怎样",
        "历史记录：报告使用 JSON",
        "用户说：报告使用 JSON",
    ],
)
async def test_literal_capture_does_not_match_non_declarations(tmp_path, monkeypatch, message):
    from agno.models.response import ModelResponse

    from devpilot.memory.policies import MemoryCapture
    from devpilot.models import DemoModel

    class Empty(DemoModel):
        def invoke(self, messages, **kwargs):
            return ModelResponse(role="assistant", content='{"memories": []}')

    monkeypatch.setattr(
        "devpilot.memory.policies.make_model", lambda settings, role: Empty(role_name=role)
    )
    assert await MemoryCapture(cfg(tmp_path)).extract(scope(), message) == []


def test_guard_uses_same_raw_or_compressed_content_as_provider(tmp_path):
    model = make_model(cfg(tmp_path, context_token_budget=800), "Planner")
    messages = [
        Message(role="user", content='{"goal":"test"}'),
        Message(role="tool", content="x" * 10000, compressed_content="short"),
    ]
    with pytest.raises(ContextBudgetExceeded):
        model.invoke(messages, compress_tool_results=False)
    model.invoke(messages, compress_tool_results=True)
    assert model.budget_checks[-1]["accepted"]


@pytest.mark.asyncio
async def test_delete_recreate_same_key_cannot_revalidate_old_snapshot(tmp_path):
    settings = cfg(tmp_path)
    service = MemoryService(settings)
    item = add(service, "output_format", "Markdown")
    manager = ContextManager(settings, service.store)
    bundle = await manager.prepare(
        scope(), "Planner", ProtectedContext(goal="analyze"), memories=[item]
    )
    service.store.delete(scope(), item.id)
    add(service, "output_format", "JSON")
    with pytest.raises(ValueError, match="memory"):
        await manager.rebuild(scope(), bundle.snapshot_ref)


@pytest.mark.asyncio
async def test_context_rejects_foreign_stale_and_mid_summary_deleted_memory(tmp_path, monkeypatch):
    settings = cfg(tmp_path, context_token_budget=1000)
    service = MemoryService(settings)
    item = add(service, "output_format", "Markdown")
    manager = ContextManager(settings, service.store)
    with pytest.raises(ValueError, match="memory"):
        await manager.prepare(
            scope("bob"), "Reviewer", ProtectedContext(goal="test"), memories=[item]
        )

    async def delete_during_summary(text, refs):
        service.store.delete(scope(), item.id)
        return "summary"

    monkeypatch.setattr(manager, "summarize", delete_during_summary)
    with pytest.raises(ValueError, match="memory"):
        await manager.prepare(
            scope(),
            "Reviewer",
            ProtectedContext(goal="test"),
            memories=[item],
            history=[{"content": "x" * 10000, "source_refs": []}],
        )


@pytest.mark.asyncio
async def test_bad_summary_sources_not_accepted(tmp_path, monkeypatch):
    from agno.models.response import ModelResponse

    from devpilot.models import DemoModel

    settings = cfg(tmp_path, context_token_budget=1600)

    class BadSummary(DemoModel):
        def invoke(self, messages, **kwargs):
            return ModelResponse(
                role="assistant",
                content=json.dumps({"summary": "invented", "source_refs": ["fake.md"]}),
            )

    monkeypatch.setattr(
        "devpilot.models.make_model", lambda settings, role: BadSummary(role_name=role)
    )
    manager = ContextManager(settings, MemoryService(settings).store)
    with pytest.raises(ValueError, match="integrity"):
        await manager.summarize("historic result", ["real.md"])


def cfg(tmp_path, **kwargs):
    return Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "state.db").as_posix(),
        vector_dir=tmp_path / "vectors",
        **kwargs,
    )


@pytest.mark.asyncio
async def test_final_call_rechecks_memory_validity(tmp_path):
    model = make_model(cfg(tmp_path), "Planner")
    model.context_validator = lambda: False
    with pytest.raises(ValueError, match="memory"):
        await model.ainvoke([Message(role="user", content='{"goal":"test"}')])


def scope(user="alice", project="default"):
    return TaskScope(user_id=user, project_id=project, session_id="session", task_id="task")


def add(service, key, value, user="alice", project="default"):
    return service.store.upsert(
        scope(user, project),
        MemoryCandidate(
            kind="user_preference",
            key=key,
            value=value,
            scope="user",
            source_type="user_explicit",
            source_ref="turn",
            source_quote=value,
        ),
    )


@pytest.mark.asyncio
async def test_guard_checks_each_provider_round_and_schema(tmp_path):
    model = make_model(cfg(tmp_path, context_token_budget=800), "Planner")
    await model.ainvoke([Message(role="user", content=json.dumps({"goal": "hello"}))])
    with pytest.raises(ContextBudgetExceeded):
        await model.ainvoke(
            [
                Message(role="user", content=json.dumps({"goal": "hello"})),
                Message(role="tool", content="超长工具结果" * 5000),
            ]
        )
    with pytest.raises(ContextBudgetExceeded):
        model.invoke(
            [Message(role="user", content="{}")],
            response_format={"type": "json_schema", "description": "schema" * 6000},
        )
    assert len(model.budget_checks) == 3
    assert model.budget_checks[-1]["accepted"] is False


@pytest.mark.asyncio
async def test_relevance_scopes_and_deleted_memory(tmp_path):
    service = MemoryService(cfg(tmp_path))
    relevant = add(service, "output_format", "Markdown")
    unrelated = add(service, "hobby", "喜欢钓鱼")
    add(service, "language", "Java", user="bob")
    result = await service.recall(scope(), "分析 Python 仓库，生成技术报告")
    assert relevant.id in {r.id for r in result}
    assert unrelated.id not in {r.id for r in result}
    service.store.delete(scope(), relevant.id)
    assert relevant.id not in {r.id for r in await service.recall(scope(), "分析仓库")}


@pytest.mark.asyncio
async def test_budget_compression_protection_snapshot_and_invalidation(tmp_path):
    settings = cfg(tmp_path, context_token_budget=1600)
    service = MemoryService(settings)
    preference = add(service, "output_format", "Markdown")
    manager = ContextManager(settings, service.store)
    protected = ProtectedContext(
        goal="分析事务失败",
        constraints=["只读"],
        facts=["SQLite"],
        todos=["检查回滚"],
        evidence_refs=["database.md"],
    )
    bundle = await manager.prepare(
        scope(),
        "Reviewer",
        protected,
        memories=[preference],
        history=[
            {"source_run_id": "run1", "content": "历史记录" * 3000, "source_refs": ["database.md"]}
        ],
        evidence=[{"source": "database.md", "content": "事务回滚" * 3000}],
    )
    assert bundle.estimated_tokens <= settings.context_token_budget
    assert bundle.protected == protected
    assert bundle.manifest.actions
    rebuilt = await ContextManager(settings, service.store).rebuild(scope(), bundle.snapshot_ref)
    assert rebuilt.protected == protected
    with pytest.raises(ValueError):
        await manager.rebuild(scope("bob"), bundle.snapshot_ref)
    service.store.delete(scope(), preference.id)
    with pytest.raises(ValueError, match="memory"):
        await manager.rebuild(scope(), bundle.snapshot_ref)


@pytest.mark.asyncio
async def test_protected_overflow_refused(tmp_path):
    settings = cfg(tmp_path, context_token_budget=800)
    manager = ContextManager(settings, MemoryService(settings).store)
    with pytest.raises(ContextBudgetExceeded):
        await manager.prepare(scope(), "Planner", ProtectedContext(goal="目标" * 10000))


@pytest.mark.asyncio
async def test_workflow_exposes_context_manifest_and_actual_checks(tmp_path):
    from devpilot.workflow import build_workflow

    settings = cfg(tmp_path)
    result = await build_workflow(settings).arun("分析事务回滚", user_id="alice")
    assert set(result.content["context_manifest"]) >= {
        "Planner",
        "Research",
        "Developer",
        "Reviewer",
    }
    assert all(
        result.content["context_manifest"][role]["provider_checks"]
        for role in result.content["context_manifest"]
    )
