import json

import pytest
from agno.models.response import ModelResponse

from devpilot.config import Settings
from devpilot.models import DemoModel
from devpilot.planning import ReviewDecision, demo_plan, validate_plan
from devpilot.review_guard import validate_delivery_context
from devpilot.structured_output import OutputValidationError, validated_response
from devpilot.workflow import build_workflow


@pytest.mark.asyncio
@pytest.mark.parametrize("output_format", ["JSON", "Markdown"])
@pytest.mark.parametrize("custom_template", [False, True])
async def test_presentation_contract_reaches_planner_reviewer_and_delivery(
    tmp_path, monkeypatch, output_format, custom_template
):
    original = DemoModel.invoke
    observed = {"Planner": [], "Reviewer": []}
    requirement = "按 QX 字段模板输出，模板未提供"

    def invoke(self, messages, **kwargs):
        payload = json.loads(next(m.content for m in reversed(messages) if m.role == "user"))
        if self.role_name in observed:
            observed[self.role_name].append(payload)
        response = original(self, messages, **kwargs)
        if self.role_name == "Planner" and custom_template:
            plan = json.loads(response.content)
            plan["custom_template_request"] = requirement
            return ModelResponse(role="assistant", content=json.dumps(plan))
        if self.role_name == "Reviewer":
            ref = payload["documents"][0]["source"]
            first = len(observed["Reviewer"]) == 1
            gap = custom_template or first
            result = {
                "verdict": "insufficient_evidence" if gap else "accept",
                "missing_custom_template": gap,
                "report": {
                    "issues": [
                        {
                            "title": "Archive policy",
                            "evidence": [ref],
                            "recommendation": "Archive uses grouped writes.",
                        }
                    ],
                    "limitations": ["指定的 QX 字段模板未提供。"]
                    if gap
                    else ["Only archive policy was inspected."],
                },
                "missing_evidence": ["QX field template"] if gap else [],
            }
            return ModelResponse(role="assistant", content=json.dumps(result))
        return response

    class Knowledge:
        def search(self, query):
            return [
                {"source": "archive.md", "content": "Archive uses grouped writes.", "score": 0.9}
            ]

    monkeypatch.setattr(DemoModel, "invoke", invoke)
    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "local.db").as_posix(),
    )
    flow = build_workflow(cfg, Knowledge())
    await flow.arun("报告使用 " + output_format, user_id="alice")
    goal = "只根据文档按我最新偏好说明归档策略。" + (requirement if custom_template else "")
    result = (await flow.arun(goal, user_id="alice")).content
    assert observed["Planner"][0]["presentation_contract"]["serialization_owner"] == "application"
    for payload in observed["Planner"] + observed["Reviewer"]:
        assert {"key": "output_format", "value": output_format} in payload["preferences"]
    contract = observed["Reviewer"][0]["presentation_contract"]
    assert contract["custom_template_request"] == (requirement if custom_template else None)
    if custom_template:
        assert len(observed["Reviewer"]) == 1
        assert result["outcome"] == "insufficient_evidence"
        assert result["limitations"][0] == "指定的 QX 字段模板未提供。"
    else:
        assert len(observed["Reviewer"]) == 2
        assert (
            observed["Reviewer"][1]["response_correction"]["errors"][0]["type"]
            == "resolved_output_format"
        )
        assert result["outcome"] == "completed"
        assert result["limitations"] == ["Only archive policy was inspected."]
    assert result["applied_preferences"] == [{"key": "output_format", "value": output_format}]
    assert result["presentation_contract"]["custom_template_request"] == (
        requirement if custom_template else None
    )
    assert result["missing_custom_template"] is custom_template
    assert ("markdown" in result) == (output_format == "Markdown")


def test_template_requirement_must_quote_the_actual_user_request():
    plan = demo_plan("只根据文档说明归档策略")
    plan["custom_template_request"] = "An invented schema requirement"
    with pytest.raises(ValueError, match="template"):
        validate_plan(plan, "只根据文档说明归档策略")


def decision_with_issues():
    return {
        "verdict": "accept",
        "report": {
            "issues": [
                {
                    "title": "Archive observation",
                    "evidence": ["doc:archive"],
                    "recommendation": "Issue #987 reports partial writes.",
                },
                {
                    "title": "Method",
                    "evidence": ["doc:archive"],
                    "recommendation": "建议测量导入耗时。",
                },
            ]
        },
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("fix", ["correct", "wrong_item", "unrelated_source"])
async def test_issue_correction_binds_exact_assertion_and_source(fix):
    payload = {
        "goal": "Review archive behavior",
        "snapshot": {
            "issues": [
                {"id": 987, "source": "repo:987"},
                {"id": 654, "source": "repo:unrelated"},
            ]
        },
    }
    requests = []

    async def invoke(request):
        from types import SimpleNamespace

        requests.append(request)
        data = decision_with_issues()
        if len(requests) == 2:
            error = request["response_correction"]["errors"][0]
            assert error["output_path"] == "/report/issues/0/evidence"
            assert error["assertion_path"] == "/report/issues/0/recommendation"
            assert error["original_assertion"] == "Issue #987 reports partial writes."
            assert error["expected_source_id"] == "repo:987"
            index = 1 if fix == "wrong_item" else error["issue_index"]
            data["report"]["issues"][index]["evidence"].append(
                "repo:unrelated" if fix == "unrelated_source" else error["expected_source_id"]
            )
        return SimpleNamespace(content=data)

    async def run():
        return await validated_response(
            invoke,
            payload,
            ReviewDecision,
            validate=lambda d: validate_delivery_context(d, payload),
        )

    if fix == "correct":
        result = await run()
        assert result["report"]["issues"][0]["evidence"] == ["doc:archive", "repo:987"]
        assert result["report"]["issues"][1]["evidence"] == ["doc:archive"]
    else:
        with pytest.raises(OutputValidationError):
            await run()
    assert len(requests) == 2
    # The original request is preserved and the helper never edits the supplied report.
    assert "response_correction" not in payload
