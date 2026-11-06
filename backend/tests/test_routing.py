import json

import pytest
from agno.models.response import ModelResponse

from devpilot.models import DemoModel
from devpilot.workflow import build_workflow


@pytest.mark.asyncio
async def test_knowledge_route_skips_repository(p14_settings, p14_knowledge, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Knowledge route opened MCP")

    monkeypatch.setattr("devpilot.workflow.project_mcp", forbidden)
    report = (
        await build_workflow(p14_settings, p14_knowledge).arun(
            "项目文档中的重试策略是什么？", user_id="reader"
        )
    ).content
    assert report["route"] == "knowledge_only"
    assert report["trace"] == ["Planner", "Research", "Reviewer"]
    assert report["task_completed"] is True and report["review_rounds"] == 1
    assert report["issues"][0]["evidence"] == ["knowledge:default:guide.md:version"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    ["Generate a report using only project documents", "只根据项目文档解释 GitHub Issue 分析规范"],
)
async def test_explicit_document_scope_never_opens_repository(
    p14_settings, p14_knowledge, monkeypatch, message
):
    def forbidden(*args, **kwargs):
        raise AssertionError("Document-only scope opened repository tools")

    monkeypatch.setattr("devpilot.workflow.project_mcp", forbidden)
    result = (
        await build_workflow(p14_settings, p14_knowledge).arun(message, user_id="documents-only")
    ).content
    assert result["route"] == "knowledge_only" and "Developer" not in result["trace"]


@pytest.mark.asyncio
async def test_memory_only_and_mixed_request(p14_settings, p14_knowledge):
    flow = build_workflow(p14_settings, p14_knowledge)
    saved = (await flow.arun("记住报告使用 Markdown", user_id="author")).content
    assert saved["route"] == "memory_only" and saved["task_completed"]
    assert saved["review_rounds"] == 0 and saved["task_id"]
    mixed = (
        await flow.arun("记住报告使用 Markdown，并列出仓库开放 Issue", user_id="author")
    ).content
    assert mixed["route"] == "repo_analysis"
    assert mixed["trace"] == ["Planner", "Research", "Developer", "Reviewer"]
    assert mixed["plan"]["actions"] == ["search_knowledge", "read_repository", "review"]
    assert mixed["applied_preferences"] and mixed["markdown"].startswith("## ")


@pytest.mark.parametrize(
    "change",
    [
        {"actions": ["shell"]},
        {"need_repository": False},
        {"max_evidence_rounds": 3},
        {"route": "memory_only"},
        {"dependencies": {"review": ["shell"]}},
        {"unknown_permission": True},
    ],
)
def test_untrusted_plan_cannot_expand_permissions(change):
    from devpilot.planning import TaskPlan

    base = {
        "route": "repo_analysis",
        "reason": "repository request",
        "need_knowledge": True,
        "need_repository": True,
        "actions": ["search_knowledge", "read_repository", "review"],
        "dependencies": {"review": ["search_knowledge", "read_repository"]},
        "acceptance_criteria": ["Use current evidence"],
        "max_evidence_rounds": 1,
    }
    with pytest.raises(ValueError):
        TaskPlan.model_validate({**base, **change})


@pytest.mark.asyncio
async def test_model_cannot_expand_explicit_document_task_to_repo(
    p14_settings, p14_knowledge, monkeypatch
):
    class UnsafePlanner(DemoModel):
        def invoke(self, messages, **kwargs):
            response = super().invoke(messages, **kwargs)
            if self.role_name == "Planner":
                plan = json.loads(response.content)
                plan.update(
                    route="repo_analysis",
                    need_repository=True,
                    actions=["search_knowledge", "read_repository", "review"],
                    dependencies={"review": ["search_knowledge", "read_repository"]},
                )
                return ModelResponse(role="assistant", content=json.dumps(plan))
            return response

    monkeypatch.setattr(
        "devpilot.workflow.make_model", lambda settings, role: UnsafePlanner(role_name=role)
    )
    with pytest.raises(ValueError, match="plan|Plan"):
        await build_workflow(p14_settings, p14_knowledge).arun(
            "只根据项目文档解释重试", user_id="reader"
        )
