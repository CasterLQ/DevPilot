import pytest

from devpilot.config import Settings
from devpilot.contracts import MemoryCandidate, TaskScope
from devpilot.memory.service import MemoryService
from devpilot.workflow import build_workflow


@pytest.mark.asyncio
async def test_empty_knowledge_does_not_claim_repository_was_read(tmp_path):
    class EmptyKnowledge:
        def search(self, query):
            return []

    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "flow.db").as_posix(),
    )
    result = await build_workflow(settings, kb=EmptyKnowledge()).arun(
        "只根据文档说明迁移规范", user_id="alice"
    )
    assert result.content["outcome"] == "insufficient_evidence"
    assert result.content["task_completed"] is False
    assert "collect_project_evidence" not in result.content["tools"]
    assert not any("依据当前仓库工具证据" in x for x in result.content["limitations"])


@pytest.mark.asyncio
async def test_language_preference_is_applied_without_optional_selector_and_removed_after_delete(
    tmp_path, monkeypatch
):
    from agno.memory import MemoryManager

    service = MemoryService(
        Settings(
            _env_file=None,
            model_provider="mock",
            database_url="sqlite:///" + (tmp_path / "memory.db").as_posix(),
        )
    )
    scope = TaskScope(user_id="alice", project_id="default", session_id="s", task_id="t")
    item = service.store.upsert(
        scope,
        MemoryCandidate(
            kind="user_preference",
            key="language",
            value="Rust",
            scope="user",
            source_type="user_explicit",
            source_ref="t",
            source_quote="我偏好Rust",
        ),
    )
    foreign = scope.model_copy(update={"user_id": "bob"})
    service.store.upsert(
        foreign,
        MemoryCandidate(
            kind="user_preference",
            key="language",
            value="Go",
            scope="user",
            source_type="user_explicit",
            source_ref="t",
            source_quote="我偏好Go",
        ),
    )
    monkeypatch.setattr(MemoryManager, "search_user_memories", lambda *a, **k: [])
    result = await service.recall(scope, "说明一个网络请求实现建议")
    assert [(m.id, m.value) for m in result] == [(item.id, "Rust")]
    service.store.delete(scope, item.id)
    assert await service.recall(scope, "说明一个网络请求实现建议") == []


@pytest.mark.integration
def test_lexical_exact_topic_recovers_dense_candidate_omission(tmp_path, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text(
        "# Observability\nTrace identifier ZYTRACING is stored for every RPC.", encoding="utf-8"
    )
    (docs / "b.md").write_text(
        "# Storage\nTransactions roll back when a batch fails.", encoding="utf-8"
    )
    kb = ProjectKnowledge(docs, tmp_path / "vectors")
    kb.reindex()
    # Simulate a genuine dense-candidate omission; lexical retrieval must still
    # use the real, locally indexed file, not this replacement result.
    monkeypatch.setattr(kb.knowledge, "search", lambda *a, **k: [])
    hits = kb.search("ZYTRACING")
    assert hits and hits[0]["source"] == "a.md"
    assert hits[0]["content_hash"]
    (docs / "a.md").unlink()
    assert kb.search("ZYTRACING") == []


@pytest.mark.asyncio
async def test_known_reference_cannot_sneak_through_unknown_candidate_citation(tmp_path):
    from devpilot.planning import ReviewDecision
    from devpilot.workflow import validate_review_decision

    decision = ReviewDecision(
        verdict="accept",
        candidate_supported=True,
        report={
            "issues": [
                {
                    "title": "Answer",
                    "evidence": ["doc:real"],
                    "recommendation": "The candidate has an invalid reference; delete it.",
                }
            ]
        },
    )
    with pytest.raises(ValueError, match="candidate"):
        validate_review_decision(
            decision, ["doc:real"], candidate="The fix is done. [source:unregistered]"
        )


def test_needs_evidence_has_empty_issues_when_sources_are_absent():
    from devpilot.planning import ReviewDecision
    from devpilot.workflow import validate_review_decision

    value = ReviewDecision(
        verdict="needs_evidence",
        report={"issues": [], "limitations": ["Need the deployment policy."]},
        missing_evidence=["Deployment policy"],
        retrieval_queries=["deployment policy"],
    )
    assert validate_review_decision(value, []).verdict == "needs_evidence"


def test_supported_generation_does_not_get_blocked_as_a_candidate():
    from devpilot.planning import ReviewDecision
    from devpilot.workflow import validate_review_decision

    value = ReviewDecision(
        verdict="accept",
        report={
            "issues": [
                {
                    "title": "Policy",
                    "evidence": ["doc:real"],
                    "recommendation": "Use the observed policy.",
                }
            ]
        },
    )
    assert validate_review_decision(value, ["doc:real"]).verdict == "accept"


def test_unknown_reference_is_rejected_even_when_review_verdict_is_negative():
    from devpilot.planning import ReviewDecision
    from devpilot.workflow import validate_review_decision

    value = ReviewDecision(
        verdict="insufficient_evidence",
        report={
            "issues": [{"title": "Gap", "evidence": ["wrong"], "recommendation": "No evidence."}]
        },
    )
    with pytest.raises(ValueError, match="unknown source"):
        validate_review_decision(value, ["doc:real"])


def test_failure_explanation_uses_real_stage_without_leaking_error_text():
    from devpilot.observability import failure_details

    details = failure_details(
        [
            {
                "event_type": "tool_failed",
                "stage": "Developer",
                "summary": {
                    "tool": "collect_project_evidence",
                    "error": "private-value-do-not-echo",
                },
            },
        ]
    )
    assert details["failure_stage"] == "Developer"
    assert details["failure_tool"] == "collect_project_evidence"
    assert "仓库" in details["reason"]
    assert "private-value" not in str(details)
    assert "仓库" not in failure_details([])["reason"]


@pytest.mark.parametrize("stage", ["Planner", "Reviewer", "Research", "Developer"])
def test_model_failure_preserves_actual_stage_without_claiming_tool_failure(stage):
    from devpilot.observability import failure_details

    details = failure_details(
        [{"event_type": "model_failed", "stage": stage, "summary": {"error": "do-not-disclose"}}]
    )
    assert details["failure_stage"] == stage
    assert details["failure_tool"] is None
    assert "do-not-disclose" not in str(details)


@pytest.mark.integration
def test_sparse_index_survives_restart_but_rejects_changed_or_foreign_material(
    tmp_path, monkeypatch
):
    from devpilot.knowledge import ProjectKnowledge

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "policy.md").write_text(
        "Only IONSTREAM is an approved streaming protocol.", encoding="utf-8"
    )
    kb = ProjectKnowledge(docs, tmp_path / "vectors")
    kb.reindex()
    restarted = ProjectKnowledge(docs, tmp_path / "vectors")
    monkeypatch.setattr(restarted.knowledge, "search", lambda *a, **k: [])
    assert restarted.search("IONSTREAM")[0]["source"] == "policy.md"
    (docs / "policy.md").write_text("Changed content", encoding="utf-8")
    assert restarted.search("IONSTREAM") == []
    foreign = ProjectKnowledge(docs, tmp_path / "vectors", project_id="foreign")
    monkeypatch.setattr(foreign.knowledge, "search", lambda *a, **k: [])
    assert foreign.search("IONSTREAM") == []


@pytest.mark.integration
def test_sparse_candidates_obey_score_threshold(tmp_path, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "policy.md").write_text("IONSTREAM protocol only.", encoding="utf-8")
    kb = ProjectKnowledge(docs, tmp_path / "vectors", min_score=0.9)
    kb.reindex()
    monkeypatch.setattr(kb.knowledge, "search", lambda *a, **k: [])
    assert kb.search("IONSTREAM unrelated extraneous") == []


@pytest.mark.integration
def test_sparse_catalog_content_must_match_its_hash(tmp_path, monkeypatch):
    import json

    from devpilot.knowledge import ProjectKnowledge

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "policy.md").write_text("IONSTREAM protocol only.", encoding="utf-8")
    kb = ProjectKnowledge(docs, tmp_path / "vectors")
    kb.reindex()
    monkeypatch.setattr(kb.knowledge, "search", lambda *a, **k: [])
    entries = json.loads(kb.catalog_path.read_text(encoding="utf-8"))
    entries[0]["content"] = "FORGEDPOLICY not in the real file"
    kb.catalog_path.write_text(json.dumps(entries), encoding="utf-8")
    assert kb.search("FORGEDPOLICY") == []


@pytest.mark.integration
def test_specific_cjk_topic_survives_unmatched_query_modifiers(tmp_path, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "privacy.md").write_text(
        "# 隐私规范\n手机号必须脱敏，原始联系方式禁止记录。", encoding="utf-8"
    )
    (docs / "release.md").write_text("# 发布规范\n回归测试完成后才能发布。", encoding="utf-8")
    kb = ProjectKnowledge(docs, tmp_path / "vectors")
    kb.reindex()
    monkeypatch.setattr(kb.knowledge, "search", lambda *a, **k: [])
    result = kb.search("隐私字段脱敏 上下文关联 traceId")
    assert result and result[0]["source"] == "privacy.md"


@pytest.mark.integration
def test_single_generic_overlap_is_not_a_relevant_sparse_hit(tmp_path, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "policy.md").write_text("alpha", encoding="utf-8")
    kb = ProjectKnowledge(docs, tmp_path / "vectors")
    kb.reindex()
    monkeypatch.setattr(kb.knowledge, "search", lambda *a, **k: [])
    assert kb.search("alpha beta gamma delta epsilon zeta") == []


def test_acceptance_requires_an_actual_answer_not_only_limitations():
    from pydantic import ValidationError

    from devpilot.planning import ReviewDecision

    with pytest.raises(ValidationError, match="answer"):
        ReviewDecision.model_validate(
            {
                "verdict": "accept",
                "report": {"issues": [], "limitations": ["Only metadata was returned."]},
            }
        )


@pytest.mark.asyncio
async def test_research_query_cannot_drop_the_original_user_topic(tmp_path, monkeypatch):
    import json

    from devpilot.models import DemoModel

    observed = []

    class IncompleteQuery(DemoModel):
        def invoke(self, messages, **kwargs):
            response = super().invoke(messages, **kwargs)
            if self.role_name == "Research" and response.tool_calls:
                response.tool_calls[0]["function"]["arguments"] = json.dumps(
                    {"query": "general guidance"}
                )
            return response

    class Knowledge:
        def search(self, query):
            observed.append(query)
            return [
                {
                    "source": "policy.md",
                    "content": "Approved transport uses AXIOMSTREAM.",
                    "score": 0.9,
                }
            ]

    monkeypatch.setattr(
        "devpilot.workflow.make_model", lambda settings, role: IncompleteQuery(role_name=role)
    )
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "topic.db").as_posix(),
    )
    await build_workflow(settings, Knowledge()).arun(
        "只根据文档解释 AXIOMSTREAM 协议", user_id="alice"
    )
    assert observed and "AXIOMSTREAM" in observed[0] and "general guidance" in observed[0]


@pytest.mark.asyncio
async def test_initial_research_transport_requires_tool_but_allows_final_summary(
    tmp_path, monkeypatch
):
    import json

    from agno.models.response import ModelResponse

    from devpilot.models import DemoModel

    original = DemoModel.invoke

    def provider(self, messages, **kwargs):
        if self.role_name == "Research" and not any(m.role == "tool" for m in messages):
            if kwargs.get("tool_choice") != {
                "type": "function",
                "function": {"name": "search_project_knowledge"},
            }:
                return ModelResponse(
                    role="assistant", content=json.dumps({"summary": "Skipped lookup"})
                )
        if self.role_name == "Research" and any(m.role == "tool" for m in messages):
            assert kwargs.get("tool_choice") is None
        return original(self, messages, **kwargs)

    class Knowledge:
        def search(self, query):
            return [{"source": "policy.md", "content": "A local policy.", "score": 0.9}]

    monkeypatch.setattr(DemoModel, "invoke", provider)
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "required.db").as_posix(),
    )
    result = await build_workflow(settings, Knowledge()).arun("只根据文档解释协议", user_id="alice")
    assert result.content["outcome"] == "completed"
    assert "search_project_knowledge" in result.content["tools"]


@pytest.mark.parametrize(
    "title", ["Authorization: 字段需要脱敏", "Authorization: Bearer synthetic-do-not-store"]
)
def test_episode_history_uses_metadata_not_sensitive_or_ambiguous_model_titles(tmp_path, title):
    from devpilot.history import HistoryService

    settings = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (tmp_path / "episode.db").as_posix(),
    )
    service = MemoryService(settings)
    scope = TaskScope(user_id="alice", project_id="default", session_id="s", task_id="t")
    history = HistoryService(service.store)
    history.save(
        scope, "解释日志规范", {"issues": [{"title": title, "evidence": ["doc:policy"]}]}, "run"
    )
    saved = history.previous(scope)
    assert saved.evidence_refs == ["doc:policy"]
    assert title not in saved.summary
    assert "synthetic-do-not-store" not in service.store.list(scope, "task_episode")[0].value
