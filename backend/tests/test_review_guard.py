import json

import pytest
from agno.models.response import ModelResponse

from devpilot.config import Settings
from devpilot.models import DemoModel
from devpilot.workflow import build_workflow


def assessment(decision, *, consistent=True, unsupported=False, conflict=False):
    pairs = [
        [i, j]
        for i, issue in enumerate(decision["report"]["issues"])
        for j, _ in enumerate(issue["evidence"])
    ]
    return {
        "checked_pairs": pairs,
        "unsupported_citations": (
            [
                {
                    "issue_index": 1,
                    "citation_index": 0,
                    "reason": "Policy cannot establish a missing user template",
                }
            ]
            if unsupported
            else []
        ),
        "recommended_verdict": decision["verdict"] if consistent else "accept",
        "decision_feedback": "The requested limited answer is already delivered"
        if not consistent
        else "Scoped assessment",
        "preference_conflicts": ["JSON is already selected by the user"] if conflict else [],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["saved_format", "allowed_unknown", "genuine_template_gap"])
async def test_verified_review_corrects_only_invalid_delivery_and_citations(
    tmp_path, monkeypatch, scenario
):
    original = DemoModel.invoke
    reviewer_inputs = []
    checker_inputs = []
    searches = []

    def provider(self, messages, **kwargs):
        if self.role_name not in {"Reviewer", "EvidenceVerifier"}:
            return original(self, messages, **kwargs)
        payload = json.loads(next(m.content for m in reversed(messages) if m.role == "user"))
        if self.role_name == "EvidenceVerifier":
            checker_inputs.append(payload)
            invalid = len(checker_inputs) == 1 and scenario != "genuine_template_gap"
            data = assessment(
                {
                    "report": payload["review_report"],
                    "verdict": "accept" if len(reviewer_inputs) > 1 else "insufficient_evidence",
                },
                consistent=not invalid,
                unsupported=invalid and scenario == "saved_format",
                conflict=invalid and scenario == "saved_format",
            )
        else:
            reviewer_inputs.append(payload)
            ref = payload["documents"][0].get("evidence_id", payload["documents"][0]["source"])
            issues = [
                {
                    "title": "Archive policy",
                    "evidence": [ref],
                    "recommendation": "Archive uses grouped writes. Throughput is unknown; measure equal-size inputs under a fixed environment.",
                }
            ]
            if scenario == "saved_format" and len(reviewer_inputs) == 1:
                issues.append(
                    {
                        "title": "Missing format",
                        "evidence": [ref],
                        "recommendation": "No format template was provided by the user.",
                    }
                )
            completed = len(reviewer_inputs) > 1
            data = {
                "verdict": "accept" if completed else "insufficient_evidence",
                "report": {"issues": issues, "limitations": []},
                "missing_evidence": [] if completed else ["missing material"],
                "retrieval_queries": [],
            }
        return ModelResponse(role="assistant", content=json.dumps(data))

    class Knowledge:
        def search(self, query):
            searches.append(query)
            return [
                {
                    "source": "archive.md",
                    "content": "Archive uses grouped writes. No measured throughput is available.",
                    "score": 0.9,
                }
            ]

    monkeypatch.setattr(DemoModel, "invoke", provider)
    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "guard.db").as_posix(),
    )
    flow = build_workflow(cfg, Knowledge())
    if scenario == "saved_format":
        await flow.arun("报告使用 JSON", user_id="alice")
        goal = "只根据文档，按我的最新偏好说明归档策略。"
    elif scenario == "allowed_unknown":
        goal = "只根据文档说明归档吞吐收益，无实测则说明未知并提出测量方法。"
    else:
        await flow.arun("报告使用 JSON", user_id="alice")
        goal = "只根据文档，按未提供的QX字段模板列出归档配置；模板字段为必需资料。"
    result = (await flow.arun(goal, user_id="alice")).content
    expected_calls = 1 if scenario == "genuine_template_gap" else 2
    assert len(reviewer_inputs) == len(checker_inputs) == expected_calls
    assert len(searches) == 1
    assert result["outcome"] == (
        "insufficient_evidence" if scenario == "genuine_template_gap" else "completed"
    )
    if scenario == "saved_format":
        assert checker_inputs[0]["preferences"] == [{"key": "output_format", "value": "JSON"}]
        assert len(result["issues"]) == 1
        assert reviewer_inputs[1]["response_correction"]["errors"]
    manifests = result["context_manifest"]
    assert "EvidenceVerifier" in manifests
    assert manifests["EvidenceVerifier"]["snapshot_ref"]
    assert manifests["EvidenceVerifier"]["verification"]["recommended_verdict"] == (
        "insufficient_evidence" if scenario == "genuine_template_gap" else "accept"
    )


@pytest.mark.parametrize("pairs", [[], [[0, 0], [0, 0]], [[0, 0], [4, 2]]])
def test_checker_must_cover_every_actual_pair_exactly_once(pairs):
    from devpilot.review_guard import ReviewCheck, validate_check

    decision = {"report": {"issues": [{"evidence": ["doc:archive"]}]}}
    check = ReviewCheck.model_validate(
        {
            "checked_pairs": pairs,
            "unsupported_citations": [],
            "recommended_verdict": "accept",
            "decision_feedback": "Scoped assessment",
            "preference_conflicts": [],
        }
    )
    with pytest.raises(ValueError, match="citation"):
        validate_check(check, decision)


@pytest.mark.asyncio
async def test_async_semantic_feedback_is_bounded_and_preserved():
    from types import SimpleNamespace

    from devpilot.planning import ReviewDecision
    from devpilot.structured_output import OutputValidationError, validated_response

    requests = []

    async def call(payload):
        requests.append(payload)
        return SimpleNamespace(
            content={
                "verdict": "insufficient_evidence",
                "report": {"issues": [], "limitations": []},
            }
        )

    async def reject(parsed):
        raise OutputValidationError(
            [
                {
                    "type": "unsupported_citation",
                    "issue_index": 0,
                    "citation_index": 0,
                    "reason": "The selected source says something else",
                }
            ]
        )

    with pytest.raises(OutputValidationError):
        await validated_response(call, {}, ReviewDecision, validate=reject)
    assert len(requests) == 2
    assert requests[1]["response_correction"]["errors"][0]["type"] == "unsupported_citation"


@pytest.mark.asyncio
async def test_verifier_transport_failure_cannot_turn_into_reviewer_retry(tmp_path, monkeypatch):
    original = DemoModel.invoke
    roles = []

    def provider(self, messages, **kwargs):
        roles.append(self.role_name)
        if self.role_name == "EvidenceVerifier":
            raise TimeoutError("synthetic verifier outage")
        return original(self, messages, **kwargs)

    class Knowledge:
        def search(self, query):
            return [{"source": "archive.md", "content": "Grouped writes are used.", "score": 0.9}]

    monkeypatch.setattr(DemoModel, "invoke", provider)
    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "unavailable.db").as_posix(),
    )
    with pytest.raises((ValueError, RuntimeError)):
        await build_workflow(cfg, Knowledge()).arun("只根据文档说明归档规则")
    assert roles.count("Reviewer") == roles.count("EvidenceVerifier") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["budget", "deleted_memory"])
async def test_verifier_budget_and_memory_guards_run_before_provider(
    tmp_path, monkeypatch, failure
):
    from devpilot import review_guard
    from devpilot.contracts import TaskScope
    from devpilot.memory.service import MemoryService

    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "guardrails.db").as_posix(),
    )
    original_provider = DemoModel.invoke
    original_factory = review_guard.models.make_model
    calls = []

    def provider(self, messages, **kwargs):
        calls.append(self.role_name)
        return original_provider(self, messages, **kwargs)

    def model(settings, role):
        result = original_factory(settings, role)
        if role == "EvidenceVerifier":
            if failure == "budget":
                result.input_budget = 1
            else:
                store = MemoryService(cfg).store
                scope = TaskScope(
                    user_id="alice", project_id="default", session_id="s", task_id="t"
                )
                item = next(x for x in store.list(scope) if x.key == "output_format")
                assert store.delete(scope, item.id)
        return result

    class Knowledge:
        def search(self, query):
            return [{"source": "archive.md", "content": "Grouped writes are used.", "score": 0.9}]

    monkeypatch.setattr(DemoModel, "invoke", provider)
    monkeypatch.setattr(review_guard.models, "make_model", model)
    flow = build_workflow(cfg, Knowledge())
    await flow.arun("报告使用 JSON", user_id="alice")
    calls.clear()
    with pytest.raises((ValueError, RuntimeError)):
        await flow.arun("只根据文档说明归档规则", user_id="alice")
    assert calls.count("Reviewer") == 1
    assert calls.count("EvidenceVerifier") == 0


@pytest.mark.asyncio
async def test_verifier_calls_use_existing_evaluation_ledger(tmp_path):
    from devpilot.evaluation.instrumentation import CallLedger, model_instrumentation

    class Knowledge:
        def search(self, query):
            return [{"source": "archive.md", "content": "Grouped writes are used.", "score": 0.9}]

    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "ledger.db").as_posix(),
    )
    ledger = CallLedger(tmp_path / "calls.jsonl", max_attempts=20, max_tokens=100000)
    try:
        with model_instrumentation(ledger):
            result = await build_workflow(cfg, Knowledge()).arun("只根据文档说明归档策略")
        assert result.content["outcome"] == "completed"
        calls = [c for c in ledger.calls() if c["role"] == "EvidenceVerifier"]
        assert len(calls) == 1
        assert calls[0]["completed"]
    finally:
        await ledger.close()


@pytest.mark.asyncio
async def test_independent_assessment_does_not_receive_reviewers_proposed_verdict(
    tmp_path, monkeypatch
):
    original = DemoModel.invoke
    observed = []

    def provider(self, messages, **kwargs):
        if self.role_name == "EvidenceVerifier":
            observed.append(
                json.loads(next(m.content for m in reversed(messages) if m.role == "user"))
            )
        return original(self, messages, **kwargs)

    class Knowledge:
        def search(self, query):
            return [{"source": "archive.md", "content": "Grouped writes are used.", "score": 0.9}]

    monkeypatch.setattr(DemoModel, "invoke", provider)
    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "independent.db").as_posix(),
    )
    await build_workflow(cfg, Knowledge()).arun("只根据文档说明归档策略")
    assert observed and "review_decision" not in observed[0]
    assert "review_report" in observed[0]


@pytest.mark.parametrize(
    "mode,issues,verdict",
    [
        ("candidate_review", True, "insufficient_evidence"),
        ("answer_generation", False, "needs_evidence"),
        ("answer_generation", True, "needs_evidence"),
    ],
)
def test_verifier_preserves_candidate_and_unfinished_routing(mode, issues, verdict):
    from devpilot.planning import ReviewDecision
    from devpilot.review_guard import ReviewCheck, enforce_check

    report = {
        "issues": [{"title": "Fact", "evidence": ["doc:a"], "recommendation": "Partial fact"}]
        if issues
        else []
    }
    decision = ReviewDecision(
        verdict=verdict,
        report=report,
        missing_evidence=["Missing fact"],
        retrieval_queries=["fact"],
    )
    check = ReviewCheck(
        checked_pairs=[[0, 0]] if issues else [],
        unsupported_citations=[],
        recommended_verdict="accept"
        if mode == "candidate_review" or not issues
        else "insufficient_evidence",
        decision_feedback="Scoped review opinion",
        preference_conflicts=[],
    )
    enforce_check(check, decision, review_mode=mode)


@pytest.mark.parametrize(
    "goal,allow",
    [
        ("只根据文档给出归档节点数量。", False),
        ("没有对照实验时标注未知并给出验证方案。", True),
        ("If measurements are unavailable, explain the gap and suggest a method.", True),
    ],
)
def test_completion_upgrade_requires_explicit_user_permission(goal, allow):
    from devpilot.planning import ReviewDecision
    from devpilot.review_guard import ReviewCheck, enforce_check
    from devpilot.structured_output import OutputValidationError

    decision = ReviewDecision(
        verdict="insufficient_evidence",
        report={
            "issues": [
                {
                    "title": "Archive",
                    "evidence": ["doc:a"],
                    "recommendation": "The requested quantity is unknown.",
                }
            ]
        },
    )
    check = ReviewCheck(
        checked_pairs=[[0, 0]],
        unsupported_citations=[],
        recommended_verdict="accept",
        decision_feedback="Unknown is explained",
        preference_conflicts=[],
    )
    if allow:
        with pytest.raises(OutputValidationError):
            enforce_check(check, decision, goal=goal)
    else:
        enforce_check(check, decision, goal=goal)


def test_resolved_format_cannot_be_reported_missing_but_custom_schema_can():
    from devpilot.planning import ReviewDecision
    from devpilot.review_guard import validate_delivery_context
    from devpilot.structured_output import OutputValidationError

    decision = ReviewDecision(
        verdict="insufficient_evidence",
        missing_custom_template=True,
        report={"issues": [], "limitations": ["未找到用户最新格式说明，无法确认格式要求。"]},
    )
    payload = {
        "goal": "按我最新格式说明归档策略",
        "preferences": [{"key": "output_format", "value": "JSON"}],
        "snapshot": {},
    }
    with pytest.raises(OutputValidationError):
        validate_delivery_context(decision, payload)
    payload["goal"] = "按QX自定义字段模板说明归档策略"
    payload["presentation_contract"] = {"custom_template_request": "QX自定义字段模板"}
    validate_delivery_context(decision, payload)


def test_named_repository_claim_requires_its_actual_source():
    from devpilot.planning import ReviewDecision
    from devpilot.review_guard import validate_delivery_context
    from devpilot.structured_output import OutputValidationError

    decision = ReviewDecision(
        verdict="accept",
        report={
            "issues": [
                {
                    "title": "Archive",
                    "evidence": ["doc:archive"],
                    "recommendation": "Issue #987 reports a failure.",
                }
            ]
        },
    )
    payload = {
        "goal": "analyze archive",
        "snapshot": {"issues": [{"id": 987, "source": "repo:987"}]},
    }
    with pytest.raises(OutputValidationError):
        validate_delivery_context(decision, payload)
    decision.report.issues[0].evidence.append("repo:987")
    validate_delivery_context(decision, payload)


@pytest.mark.asyncio
async def test_memory_deleted_during_verifier_request_cannot_complete_with_stale_preferences(
    tmp_path, monkeypatch
):
    from devpilot.contracts import TaskScope
    from devpilot.memory.service import MemoryService

    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "changed.db").as_posix(),
    )
    original = DemoModel.invoke
    calls = []

    def provider(self, messages, **kwargs):
        calls.append(self.role_name)
        if self.role_name == "EvidenceVerifier":
            store = MemoryService(cfg).store
            scope = TaskScope(user_id="alice", project_id="default", session_id="s", task_id="t")
            item = next(m for m in store.list(scope) if m.key == "output_format")
            assert store.delete(scope, item.id)
        return original(self, messages, **kwargs)

    class Knowledge:
        def search(self, query):
            return [{"source": "archive.md", "content": "Grouped writes are used.", "score": 0.9}]

    monkeypatch.setattr(DemoModel, "invoke", provider)
    flow = build_workflow(cfg, Knowledge())
    await flow.arun("报告使用 JSON", user_id="alice")
    calls.clear()
    with pytest.raises((ValueError, RuntimeError)):
        await flow.arun("只根据文档说明归档规则", user_id="alice")
    assert calls.count("Reviewer") == calls.count("EvidenceVerifier") == 1
