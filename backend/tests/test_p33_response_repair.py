import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from devpilot.planning import ReviewDecision
from devpilot.workflow import validate_review_decision


def answer():
    return {
        "verdict": "accept",
        "report": {
            "issues": [{"title": "Policy", "evidence": ["doc:policy"], "recommendation": "Fact"}],
            "limitations": [],
        },
    }


def test_actionable_gap_cannot_end_when_local_search_remains():
    decision = ReviewDecision.model_validate(
        {
            "verdict": "insufficient_evidence",
            "report": {"issues": [], "limitations": ["Policy not yet retrieved"]},
            "missing_evidence": ["policy"],
            "retrieval_queries": ["policy"],
        }
    )
    with pytest.raises(ValueError, match="supplement"):
        validate_review_decision(decision, [], local_search_available=True)
    assert validate_review_decision(decision, [], local_search_available=False) is decision


@pytest.mark.asyncio
async def test_schema_repair_is_bounded_and_does_not_silently_remove_fields():
    from devpilot.structured_output import validated_response

    invalid = answer()
    invalid["report"]["issues"][0]["extra_note"] = "untrusted content"
    requests = []

    async def call(payload):
        requests.append(payload)
        content = invalid if len(requests) == 1 else answer()
        return SimpleNamespace(content=json.dumps(content))

    parsed = await validated_response(call, {"goal": "explain policy"}, ReviewDecision)
    assert parsed["report"]["issues"][0]["evidence"] == ["doc:policy"]
    assert len(requests) == 2
    feedback = requests[1]["response_correction"]
    assert "extra_note" in json.dumps(feedback)
    assert "untrusted content" not in json.dumps(feedback)
    assert "response_correction" not in requests[0]

    requests.clear()

    async def always_invalid(payload):
        requests.append(payload)
        return SimpleNamespace(content=json.dumps(invalid))

    with pytest.raises(ValidationError):
        await validated_response(always_invalid, {}, ReviewDecision)
    assert len(requests) == 2


@pytest.mark.asyncio
async def test_transport_failure_is_not_a_schema_retry():
    from devpilot.structured_output import validated_response

    calls = []

    async def fail(payload):
        calls.append(payload)
        raise TimeoutError("transport")

    with pytest.raises(TimeoutError):
        await validated_response(fail, {}, ReviewDecision)
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_decision_correction_uses_real_capability_without_rewriting_verdict():
    from devpilot.structured_output import validated_response

    calls = []

    async def call(payload):
        calls.append(payload)
        return SimpleNamespace(
            content={
                "verdict": "insufficient_evidence" if len(calls) == 1 else "needs_evidence",
                "report": {"issues": [], "limitations": []},
                "missing_evidence": ["policy"],
                "retrieval_queries": ["policy"],
            }
        )

    def validate(decision):
        validate_review_decision(decision, [], local_search_available=True)

    result = await validated_response(call, {}, ReviewDecision, validate=validate)
    assert result["verdict"] == "needs_evidence"
    assert len(calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("extra_at_top", [False, True])
async def test_workflow_repairs_reviewer_schema_without_repeating_evidence_tools(
    tmp_path, monkeypatch, extra_at_top
):
    from agno.models.response import ModelResponse

    from devpilot.config import Settings
    from devpilot.models import DemoModel
    from devpilot.workflow import build_workflow

    searches = []
    reviewer_calls = []

    class Model(DemoModel):
        def invoke(self, messages, **kwargs):
            response = super().invoke(messages, **kwargs)
            if self.role_name == "Reviewer":
                reviewer_calls.append(messages)
                if len(reviewer_calls) == 1:
                    data = json.loads(response.content)
                    target = data if extra_at_top else data["report"]["issues"][0]
                    target["extra_note"] = "not in schema"
                    return ModelResponse(role="assistant", content=json.dumps(data))
            return response

    class Knowledge:
        def search(self, query):
            searches.append(query)
            return [{"source": "policy.md", "content": "Transport uses QUARTZ.", "score": 0.9}]

    monkeypatch.setattr("devpilot.workflow.make_model", lambda cfg, role: Model(role_name=role))
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "flow.db").as_posix(),
    )
    output = await build_workflow(settings, Knowledge()).arun("只根据文档解释QUARTZ")
    assert output.content["outcome"] == "completed"
    assert len(reviewer_calls) == 2
    assert len(searches) == 1


@pytest.mark.asyncio
async def test_research_summary_format_cannot_discard_successfully_collected_evidence(
    tmp_path, monkeypatch
):
    from agno.models.response import ModelResponse

    from devpilot.config import Settings
    from devpilot.models import DemoModel
    from devpilot.workflow import build_workflow

    class Model(DemoModel):
        def invoke(self, messages, **kwargs):
            response = super().invoke(messages, **kwargs)
            if self.role_name == "Research" and not response.tool_calls:
                return ModelResponse(role="assistant", content='{"summary":"unclosed}')
            return response

    class Knowledge:
        def search(self, query):
            return [{"source": "transport.md", "content": "Use QUARTZ.", "score": 0.9}]

    monkeypatch.setattr("devpilot.workflow.make_model", lambda cfg, role: Model(role_name=role))
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "research.db").as_posix(),
    )
    result = (await build_workflow(settings, Knowledge()).arun("只根据文档解释QUARTZ")).content
    assert result["outcome"] == "completed"
    assert result["issues"][0]["evidence"] == ["transport.md"]


@pytest.mark.parametrize("assessment", [None, False])
def test_candidate_accept_requires_positive_original_candidate_assessment(assessment):
    data = answer()
    if assessment is not None:
        data["candidate_supported"] = assessment
    with pytest.raises(ValueError, match="[Cc]andidate"):
        parsed = ReviewDecision.model_validate(data)
        validate_review_decision(parsed, ["doc:policy"], candidate="An original assertion")
