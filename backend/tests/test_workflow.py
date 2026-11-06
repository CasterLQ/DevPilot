import json

import pytest
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb

from devpilot.config import Settings
from devpilot.workflow import build_workflow, validate_report


@pytest.mark.asyncio
async def test_developer_preamble_does_not_corrupt_collector_evidence(tmp_path, monkeypatch):
    from devpilot.models import DemoModel

    class PreambleModel(DemoModel):
        def invoke(self, messages, **kwargs):
            response = super().invoke(messages, **kwargs)
            if self.role_name == "Developer" and response.tool_calls:
                response.content = "I will collect the repository evidence now."
            return response

    monkeypatch.setattr(
        "devpilot.workflow.make_model", lambda settings, role: PreambleModel(role_name=role)
    )
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "preamble.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    result = await build_workflow(settings).arun("analyze", user_id="preamble-test")
    assert len(result.content["issues"]) == 3
    assert "collect_project_evidence" in result.content["tools"]
    assert result.content["commits"]


@pytest.mark.asyncio
async def test_developer_required_tool_collects_repository_and_mcp_together(tmp_path, monkeypatch):
    from devpilot.models import DemoModel

    class RequiredCollectorModel(DemoModel):
        def invoke(self, messages, **kwargs):
            if self.role_name == "Developer":
                assert kwargs.get("tool_choice") == {
                    "type": "function",
                    "function": {"name": "collect_project_evidence"},
                }
            return super().invoke(messages, **kwargs)

    monkeypatch.setattr(
        "devpilot.workflow.make_model",
        lambda settings, role: RequiredCollectorModel(role_name=role),
    )
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "collector.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    result = await build_workflow(settings).arun("analyze", user_id="collector-test")
    assert {"collect_project_evidence", "get_repository_snapshot", "get_project_summary"} <= set(
        result.content["tools"]
    )
    assert result.content["commits"]


@pytest.mark.asyncio
async def test_research_tool_failure_stops_workflow_without_retry(tmp_path, monkeypatch):
    from agno.run.base import RunStatus

    from devpilot.models import DemoModel

    entered_roles = []

    class UnavailableKnowledge:
        def search(self, query):
            raise ValueError("Knowledge tool unavailable")

    def model(settings, role):
        entered_roles.append(role)
        return DemoModel(role_name=role)

    monkeypatch.setattr("devpilot.workflow.make_model", model)
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "failure.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    from devpilot.workflow import scoped_session

    # Native Parallel converts child exceptions to failed StepOutput; the route
    # boundary raises a controlled error and preserves ERROR persistence.
    with pytest.raises(ValueError, match="branch failed"):
        await build_workflow(settings, UnavailableKnowledge()).arun(
            "analyze", user_id="failure-test", session_id="failed"
        )
    session = SqliteDb(db_file=str(settings.db_file)).get_session(
        "dp-" + scoped_session("failure-test", "failed"),
        session_type=SessionType.WORKFLOW,
        user_id="failure-test",
    )
    assert session.runs[-1].status == RunStatus.error
    assert entered_roles.count("Research") == 1
    # The other independent read-only branch may already have started.
    assert entered_roles.count("Developer") <= 1
    assert "Reviewer" not in entered_roles


@pytest.mark.asyncio
async def test_repeated_research_preserves_all_retrieved_evidence(tmp_path, monkeypatch):
    from agno.models.response import ModelResponse

    from devpilot.models import DemoModel

    class TwoSearchModel(DemoModel):
        def invoke(self, messages, **kwargs):
            if self.role_name == "Research" and not any(m.role == "tool" for m in messages):
                return ModelResponse(
                    role="assistant",
                    tool_calls=[
                        {
                            "id": f"search-{topic}",
                            "type": "function",
                            "function": {
                                "name": "search_project_knowledge",
                                "arguments": json.dumps({"query": topic}),
                            },
                        }
                        for topic in ("reliability", "security")
                    ],
                )
            return super().invoke(messages, **kwargs)

    class TopicKnowledge:
        def search(self, query):
            # Queries can include the original task as well as a selected topic;
            # this fixture represents real documents, not query-string filenames.
            topic = "reliability" if "reliability" in query else "security"
            return [{"source": f"{topic}.md", "content": topic, "score": 0.9}]

    monkeypatch.setattr(
        "devpilot.workflow.make_model", lambda settings, role: TwoSearchModel(role_name=role)
    )
    settings = Settings(
        _env_file=None, database_url="sqlite:///" + (tmp_path / "search.db").as_posix()
    )
    result = await build_workflow(settings, TopicKnowledge()).arun(
        "analyze repository", user_id="research-test"
    )
    assert {doc["source"] for doc in result.content["documents"]} == {
        "reliability.md",
        "security.md",
    }


def test_reviewer_rejects_fabricated_source():
    with pytest.raises(ValueError, match="source"):
        validate_report(
            {"issues": [{"title": "fake", "evidence": ["invented.md"], "recommendation": "fix"}]},
            [],
        )


@pytest.mark.asyncio
@pytest.mark.integration
async def test_workflow_real_tools_persistence_and_user_isolation(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "state.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    from devpilot.knowledge import ProjectKnowledge

    kb = ProjectKnowledge(settings.knowledge_dir, settings.vector_dir)
    kb.reindex()
    flow = build_workflow(settings, kb)
    result = await flow.arun(
        "帮我分析仓库中最近的提交和未解决 Issue，结合项目技术文档，整理优先处理的三个问题",
        user_id="alice",
        session_id="test-alice",
    )
    report = result.content if isinstance(result.content, dict) else json.loads(result.content)
    assert len(report["issues"]) == 3
    assert report["mode"] == "mock"
    assert all(issue["evidence"] for issue in report["issues"])
    assert report["trace"] == ["Planner", "Research", "Developer", "Reviewer"]
    assert "get_project_summary" in report["tools"]
    fresh = SqliteDb(db_file=str(settings.db_file))
    session = fresh.get_session(
        result.session_id, session_type=SessionType.WORKFLOW, user_id="alice"
    )
    assert session and session.runs
    assert (
        fresh.get_session(result.session_id, session_type=SessionType.WORKFLOW, user_id="bob")
        is None
    )


@pytest.mark.asyncio
async def test_same_client_session_id_is_scoped_per_user(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "state.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    flow = build_workflow(settings)
    alice = await flow.arun("alice private task", user_id="alice", session_id="same")
    assert alice.content["documents"] == []
    assert all(
        source.startswith("mock:issue:")
        for issue in alice.content["issues"]
        for source in issue["evidence"]
    )
    assert any("未检索到" in limitation for limitation in alice.content["limitations"])
    bob = await flow.arun("bob private task", user_id="bob", session_id="same")
    assert alice.session_id != bob.session_id
    fresh = SqliteDb(db_file=str(settings.db_file))
    a = fresh.get_session(alice.session_id, session_type=SessionType.WORKFLOW, user_id="alice")
    b = fresh.get_session(bob.session_id, session_type=SessionType.WORKFLOW, user_id="bob")
    assert len(a.runs) == len(b.runs) == 1


@pytest.mark.asyncio
async def test_stream_dispatch_and_repeat_session(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "stream.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    flow = build_workflow(settings)
    first = await flow.arun("first", user_id="alice", session_id="repeat")
    events = flow.arun(
        "second", user_id="alice", session_id=first.session_id, stream=True, stream_events=True
    )
    assert hasattr(events, "__aiter__")
    collected = [event async for event in events]
    assert collected
