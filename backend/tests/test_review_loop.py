import json

import pytest
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.models.response import ModelResponse
from agno.run.base import RunStatus

from devpilot.models import DemoModel
from devpilot.workflow import build_workflow


def reviewer_double(monkeypatch, decisions):
    rounds = []

    class Reviewer(DemoModel):
        def invoke(self, messages, **kwargs):
            if self.role_name == "Reviewer":
                state = json.loads(next(m.content for m in reversed(messages) if m.role == "user"))
                rounds.append(state)
                return ModelResponse(
                    role="assistant",
                    content=json.dumps(decisions[min(len(rounds) - 1, len(decisions) - 1)]),
                )
            return super().invoke(messages, **kwargs)

    monkeypatch.setattr(
        "devpilot.workflow.make_model", lambda settings, role: Reviewer(role_name=role)
    )
    return rounds


@pytest.mark.asyncio
@pytest.mark.parametrize("second_accept", [False, True])
async def test_at_most_one_supplement_and_two_reviews(p14_settings, monkeypatch, second_accept):
    needs = {
        "verdict": "needs_evidence",
        "report": {"issues": [], "limitations": ["需要重试规范"]},
        "missing_evidence": ["重试规范"],
        "retrieval_queries": ["retry policy"],
    }
    accepted = {
        "verdict": "accept",
        "report": {
            "issues": [
                {"title": "策略", "evidence": ["policy.md"], "recommendation": "按规范执行"}
            ],
            "limitations": [],
        },
        "missing_evidence": [],
        "retrieval_queries": [],
    }
    rounds = reviewer_double(monkeypatch, [needs, accepted if second_accept else needs])
    queries = []

    class Knowledge:
        def search(self, query):
            queries.append(query)
            if query != "retry policy":
                return []
            return [{"source": "policy.md", "content": "retry at most three times", "score": 1.0}]

    report = (
        await build_workflow(p14_settings, Knowledge()).arun(
            "项目文档中的重试策略？", user_id="review"
        )
    ).content
    assert report["review_rounds"] == len(rounds) == 2
    assert queries.count("retry policy") == 1
    assert report["task_completed"] is second_accept
    assert report["outcome"] == ("completed" if second_accept else "insufficient_evidence")
    assert report["supplemental_rounds"] == 1
    assert rounds[0]["documents"] == []
    assert rounds[1]["documents"][0]["source"] == "policy.md"
    assert report["context_manifest"]["ReviewerRound2"]["source_refs"] == ["policy.md"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid", ["unknown_source", "invalid_schema", "denied", "contradictory_accept"]
)
async def test_invalid_evidence_or_permissions_stop_without_retrieval(
    p14_settings, p14_knowledge, monkeypatch, invalid
):
    searches = []
    original_search = p14_knowledge.search

    def search(query):
        searches.append(query)
        return original_search(query)

    monkeypatch.setattr(p14_knowledge, "search", search)
    decision = {
        "verdict": "accept",
        "report": {
            "issues": [{"title": "problem", "evidence": ["unknown.md"], "recommendation": "fix"}]
        },
        "missing_evidence": [],
        "retrieval_queries": [],
    }
    if invalid == "invalid_schema":
        decision = {"verdict": "invented"}
    if invalid == "contradictory_accept":
        decision["missing_evidence"] = ["unavailable stored framework"]
        decision["retrieval_queries"] = ["framework"]
        decision["report"]["issues"][0]["evidence"] = ["knowledge:default:guide.md:version"]
    rounds = reviewer_double(monkeypatch, [decision])
    if invalid == "denied":

        async def denied(*args, **kwargs):
            return {"error": "access_denied"}

        monkeypatch.setattr("devpilot.workflow.call_tool", denied)
    with pytest.raises(ValueError):
        await build_workflow(p14_settings, p14_knowledge).arun(
            "分析仓库" if invalid == "denied" else "项目文档的重试策略？",
            user_id="invalid",
            session_id=invalid,
        )
    # One tool-free schema correction is allowed, while both invalid responses
    # must still terminate without any supplemental retrieval.
    assert len(rounds) == (0 if invalid == "denied" else 2)
    if invalid != "denied":
        assert len(searches) == 1
    sessions = SqliteDb(db_file=str(p14_settings.db_file)).get_sessions(
        session_type=SessionType.WORKFLOW, user_id="invalid"
    )
    assert sessions[0].runs[-1].status == RunStatus.error


@pytest.mark.asyncio
async def test_empty_evidence_cannot_be_completed(p14_settings):
    class Empty:
        def search(self, query):
            return []

    result = (
        await build_workflow(p14_settings, Empty()).arun("文档中的不存在策略？", user_id="empty")
    ).content
    assert result["outcome"] == "insufficient_evidence" and not result["task_completed"]
    assert result["review_rounds"] <= 2


@pytest.mark.asyncio
async def test_plan_can_disallow_supplement(p14_settings, p14_knowledge, monkeypatch):
    class NoSupplement(DemoModel):
        def invoke(self, messages, **kwargs):
            response = super().invoke(messages, **kwargs)
            if self.role_name == "Planner":
                plan = json.loads(response.content)
                plan["max_evidence_rounds"] = 0
                response.content = json.dumps(plan)
            if self.role_name == "Reviewer":
                response.content = json.dumps(
                    {
                        "verdict": "needs_evidence",
                        "report": {"issues": []},
                        "missing_evidence": ["missing policy"],
                        "retrieval_queries": ["policy"],
                    }
                )
            return response

    monkeypatch.setattr(
        "devpilot.workflow.make_model", lambda settings, role: NoSupplement(role_name=role)
    )
    result = (
        await build_workflow(p14_settings, p14_knowledge).arun(
            "项目文档策略？", user_id="no-supplement"
        )
    ).content
    assert result["outcome"] == "insufficient_evidence" and result["review_rounds"] == 1
    assert result["supplemental_rounds"] == 0


def test_completion_contract_rejects_false_success():
    from devpilot.contracts import TaskResult

    with pytest.raises(ValueError):
        TaskResult(
            outcome="insufficient_evidence",
            task_completed=True,
            route="knowledge_only",
            task_id="t",
            project_id="p",
            review_rounds=1,
        )


@pytest.mark.asyncio
async def test_native_stream_preserves_insufficient_outcome(p14_settings):
    class Empty:
        def search(self, query):
            return []

    flow = build_workflow(p14_settings, Empty())
    events = [
        event
        async for event in flow.arun(
            "项目文档中的未知策略？", user_id="stream-empty", stream=True, stream_events=True
        )
    ]
    completed = [event for event in events if getattr(event, "event", None) == "WorkflowCompleted"]
    assert completed and completed[-1].content["outcome"] == "insufficient_evidence"
    assert completed[-1].content["task_completed"] is False
    stored = SqliteDb(db_file=str(p14_settings.db_file)).get_sessions(
        session_type=SessionType.WORKFLOW, user_id="stream-empty"
    )[0]
    assert stored.runs[-1].content["task_completed"] is False
