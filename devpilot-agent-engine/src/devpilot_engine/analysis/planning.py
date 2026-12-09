"""Bounded plans and immutable branch contracts; models never grant permissions."""

import re
from copy import deepcopy
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from devpilot_engine.analysis.contracts import TaskScope


def requested_route(goal: str) -> str:
    text = goal.lower()
    if re.search(
        r"(?:只|仅)(?:根据|依据|使用|参考|查阅).{0,12}(?:文档|知识)|\bonly\b.{0,24}\b(?:documents?|documentation|knowledge)\b",
        text,
    ):
        return "knowledge_only"
    if any(word in text for word in ("仓库", "提交", "代码评审", "源码", "函数", "符号")) or re.search(
        r"\b(?:repo|repository|repositories|commits?|issues?|github|pull\s+requests?|pr\s*#?\d+|diff)\b",
        text,
    ):
        return "repo_analysis"
    if any(
        word in text for word in ("文档", "知识", "规范", "knowledge", "document", "策略是什么")
    ):
        return "knowledge_only"
    return "repo_analysis"


def extract_pr_number(goal: str) -> int | None:
    """Extract an explicit GitHub PR number from the user goal (e.g. 'PR #42', 'pull/42')."""
    match = re.search(
        r"(?i)(?:\bpull\s+request\s*#?|\bpr\s*#?|/pull/)(\d{1,7})\b",
        goal,
    )
    if not match:
        return None
    number = int(match.group(1))
    return number if 1 <= number <= 10_000_000 else None


def pure_memory_request(message: str, captured: list) -> bool:
    if not captured or re.search(
        r"仓库|提交|issue|commit|repo|分析|排查|检查|查询|列出|解释|如何|什么|\?|？", message, re.I
    ):
        return False
    # Every clause must be an explicit preference/fact statement; unknown trailing work is not swallowed.
    clauses = [c.strip() for c in re.split(r"[，,。；;\n]|并且|然后|并", message) if c.strip()]
    return bool(clauses) and all(
        re.match(r"^(?:请)?(?:记住)?\s*(?:我负责|报告使用|报告用|输出使用|偏好|项目使用)", c)
        for c in clauses
    )


class TaskPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    route: Literal["memory_only", "knowledge_only", "repo_analysis"]
    reason: str = Field(min_length=1, max_length=1000)
    need_knowledge: bool
    need_repository: bool
    actions: list[Literal["search_knowledge", "read_repository", "review"]]
    dependencies: dict[str, list[str]]
    acceptance_criteria: list[str] = Field(min_length=1, max_length=5)
    max_evidence_rounds: int = Field(default=1, ge=0, le=1)
    custom_template_request: str | None = Field(
        default=None,
        min_length=1,
        max_length=500,
        description="Exact quote from goal explicitly requiring an additional field template or schema. Use null for JSON/Markdown serialization or references to saved output preferences.",
    )

    @model_validator(mode="after")
    def consistent_plan(self):
        if self.route == "memory_only":
            raise ValueError("memory_only is reserved for server-confirmed capture")
        repo = self.route == "repo_analysis"
        expected = ["search_knowledge"] + (["read_repository"] if repo else []) + ["review"]
        dependencies = {"review": expected[:-1]}
        if (
            not self.need_knowledge
            or self.need_repository != repo
            or self.actions != expected
            or self.dependencies != dependencies
        ):
            raise ValueError("Inconsistent task plan")
        if any(not c.strip() or len(c) > 500 for c in self.acceptance_criteria):
            raise ValueError("Invalid acceptance criteria")
        return self


def validate_plan(plan: dict, goal: str) -> TaskPlan:
    parsed = TaskPlan.model_validate(plan)
    if parsed.route != requested_route(goal):
        raise ValueError("Plan exceeds requested route or omits required evidence")
    if parsed.custom_template_request is not None and (
        not parsed.custom_template_request.strip() or parsed.custom_template_request not in goal
    ):
        raise ValueError("Custom template requirement must quote the actual user goal")
    return parsed


def presentation_contract(custom_template_request=None):
    return {
        "serialization_owner": "application",
        "format_preference_key": "output_format",
        "custom_template_request": custom_template_request,
    }


def demo_plan(goal: str) -> dict:
    repo = requested_route(goal) == "repo_analysis"
    actions = ["search_knowledge"] + (["read_repository"] if repo else []) + ["review"]
    return dict(
        route="repo_analysis" if repo else "knowledge_only",
        reason="Offline deterministic plan for requested evidence",
        need_knowledge=True,
        need_repository=repo,
        actions=actions,
        dependencies={"review": actions[:-1]},
        acceptance_criteria=["Only cite collected sources; disclose missing evidence"],
        max_evidence_rounds=1,
    )


class BranchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: TaskScope
    documents: list[dict] = Field(default_factory=list)
    repository: dict = Field(default_factory=dict)
    tool_events: list[str] = Field(default_factory=list)
    context_manifest: dict = Field(default_factory=dict)
    details: dict = Field(default_factory=dict)


class EvidenceBundle(BranchResult):
    pass


def merge_evidence(results: list[BranchResult]) -> EvidenceBundle:
    if not results or any(r.scope != results[0].scope for r in results):
        raise ValueError("Evidence scope mismatch")
    bundle = EvidenceBundle(scope=results[0].scope)
    seen = set()
    for result in results:
        for doc in result.documents:
            key = (doc["source"], sha256(doc["content"].encode()).hexdigest())
            if key not in seen:
                bundle.documents.append(deepcopy(doc))
                seen.add(key)
        if result.repository:
            if bundle.repository and bundle.repository != result.repository:
                raise ValueError("Conflicting repository evidence")
            bundle.repository = deepcopy(result.repository)
        bundle.tool_events.extend(result.tool_events)
        bundle.context_manifest.update(deepcopy(result.context_manifest))
        bundle.details.update(deepcopy(result.details))
    return bundle


class IssueReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=2000)
    evidence: list[str] = Field(min_length=1, max_length=25)
    recommendation: str = Field(min_length=1, max_length=8000)


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issues: list[IssueReport] = Field(max_length=3)
    limitations: list[str] = Field(default_factory=list, max_length=20)


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["accept", "needs_evidence", "insufficient_evidence"]
    candidate_supported: bool | None = Field(
        default=None,
        description="candidate_review only: whether the ORIGINAL candidate is fully supported, not whether your review report is correct. False includes contradicted or unverified claims. answer_generation uses null.",
    )
    missing_custom_template: bool = Field(
        default=False,
        description="True only when the explicitly requested additional field template/schema is missing. Saved JSON/Markdown presentation is handled by the application and is not missing evidence.",
    )
    report: Report = Field(
        description="Deliver the answer in report.issues: title is the topic, recommendation contains the supported facts, evidence lists their exact source IDs. An accept decision requires at least one such answer; limitations alone are not an answer."
    )
    missing_evidence: list[str] = Field(default_factory=list, max_length=5)
    retrieval_queries: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def check_queries(self):
        if self.missing_custom_template and self.verdict == "accept":
            raise ValueError("Missing required custom template prevents acceptance")
        if self.candidate_supported is not None and (
            (self.verdict == "accept") != self.candidate_supported
        ):
            raise ValueError("Candidate assessment contradicts verdict")
        if self.verdict == "accept" and not self.report.issues:
            raise ValueError("Acceptance requires an evidence-backed answer")
        if any(not q.strip() or len(q) > 200 for q in self.retrieval_queries):
            raise ValueError("Invalid supplemental query")
        if self.verdict == "accept" and (self.missing_evidence or self.retrieval_queries):
            raise ValueError("Acceptance contradicts evidence gaps")
        if self.verdict == "needs_evidence" and (
            not self.missing_evidence or not self.retrieval_queries
        ):
            raise ValueError("Supplement requires a stated gap and query")
        return self
