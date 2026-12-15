"""Unit tests for Phase 2 context engineering (tokenizer, observation masking, prefix hash) and memory upgrades."""

from __future__ import annotations

import asyncio
import json
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from agno.models.message import Message
from agno.models.response import ModelResponse

from devpilot_engine.analysis.config import Settings
from devpilot_engine.analysis.context.contracts import ProtectedContext
from devpilot_engine.analysis.context.manager import ContextManager, mask_tool_observations
from devpilot_engine.analysis.context.model_guard import BudgetGuardMixin
from devpilot_engine.analysis.context.tokenizer import (
    _load_backend,
    count_text_tokens,
    excerpt_to_token_budget,
    tokenizer_backend,
)
from devpilot_engine.analysis.contracts import MemoryCandidate, MemoryRecord, TaskScope
from devpilot_engine.analysis.memory.policies import literal_declarations, resolve_memory_conflicts
from devpilot_engine.analysis.memory.service import MemoryService


def _settings(budget: int = 1200) -> Settings:
    return Settings(
        model_provider="mock",
        workspace_root=Path("."),
        knowledge_dir=Path("."),
        vector_dir=Path("."),
        context_token_budget=budget,
        context_compress_ratio=0.75,
        tool_result_token_budget=120,
        memory_recall_limit=5,
        execution_guard=lambda _role: None,
        provider_recorder=lambda *_args, **_kwargs: None,
    )


def _scope() -> TaskScope:
    return TaskScope(
        tenant_id="tenant-1",
        user_id="user-1",
        project_id="proj-1",
        session_id="sess-1",
        task_id="task-1",
    )


class _FakeMemoryStore:
    def __init__(self, initial: list[MemoryRecord] | None = None):
        self.records: dict[str, MemoryRecord] = {r.id: r for r in (initial or [])}

    def list(self, scope, kind=None):
        items = list(self.records.values())
        if kind is not None:
            items = [i for i in items if i.kind == kind]
        return sorted(items, key=lambda i: i.updated_at, reverse=True)

    def upsert(self, scope, candidate: MemoryCandidate, *, authorize=None):
        key_id = f"{candidate.kind}:{candidate.key}"
        old = self.records.get(key_id)
        now = time.time()
        rec = MemoryRecord(
            **candidate.model_dump(),
            id=key_id,
            version=(old.version + 1) if old else 1,
            created_at=old.created_at if old else now,
            updated_at=now,
        )
        self.records[key_id] = rec
        return rec


class _FakeSnapshots:
    def __init__(self):
        self.saved = {}

    def save(self, scope, bundle):
        self.saved[bundle.snapshot_ref] = (bundle.memory_fingerprint, bundle.model_dump_json())

    def load(self, scope, ref):
        return self.saved.get(ref)


class ContextEngineeringTests(unittest.TestCase):
    def test_excerpt_to_token_budget_anchors_query_match_and_respects_budget(self):
        lines = ["# Retry Policy\n"] + [f"filler line {i} unrelated log detail\n" for i in range(60)]
        lines.append("critical rule: max_retries=3 with exponential backoff jitter\n")
        content = "".join(lines)
        excerpt = excerpt_to_token_budget(content, max_tokens=60, query="max_retries exponential backoff")
        self.assertLessEqual(count_text_tokens(excerpt), 60)
        self.assertIn("max_retries=3", excerpt)
        self.assertIn("# Retry Policy", excerpt)

    def test_observation_masking_and_canonical_prefix_hash(self):
        scope = _scope()
        now = time.time()
        m1 = MemoryRecord(
            id="m1",
            kind="user_preference",
            key="output_format",
            value="Markdown",
            scope="user",
            source_type="user_explicit",
            source_ref="t0",
            source_quote="报告使用 Markdown",
            version=1,
            created_at=now,
            updated_at=now,
        )
        m2 = MemoryRecord(
            id="m2",
            kind="project_fact",
            key="vector_store",
            value="Milvus",
            scope="project",
            source_type="user_explicit",
            source_ref="t0",
            source_quote="向量库使用 Milvus",
            version=1,
            created_at=now,
            updated_at=now,
        )
        store = _FakeMemoryStore([m1, m2])
        snaps = _FakeSnapshots()
        manager = ContextManager(_settings(budget=1400), store, snaps)

        bulky_old_turn = "verbose tool stdout " * 140
        history = [
            {"source_run_id": "r1", "content": bulky_old_turn, "source_refs": ["kb:1"]},
            {"source_run_id": "r2", "content": bulky_old_turn, "source_refs": ["kb:2"]},
            {"source_run_id": "r3", "content": "recent turn 3", "source_refs": ["kb:3"]},
            {"source_run_id": "r4", "content": "recent turn 4", "source_refs": ["kb:4"]},
        ]
        protected = ProtectedContext(goal="分析 Milvus 检索与超时策略", constraints=["no shell", "read only"])

        bundle_a = asyncio.run(manager.prepare(scope, "Research", protected, memories=[m1, m2], history=history))
        bundle_b = asyncio.run(manager.prepare(scope, "Research", protected, memories=[m2, m1], history=history))

        self.assertEqual(bundle_a.manifest.masked_observations, 2)
        self.assertGreater(bundle_a.manifest.compression_saved_tokens, 0)
        self.assertTrue(bundle_a.payload["history"][0]["masked_observation"])
        self.assertEqual(bundle_a.payload["history"][0]["source_refs"], ["kb:1"])
        self.assertEqual(bundle_a.payload["history"][-1]["content"], "recent turn 4")
        self.assertEqual(bundle_a.manifest.prefix_hash, bundle_b.manifest.prefix_hash)
        self.assertEqual(
            bundle_a.manifest.cacheable_prefix_tokens, bundle_b.manifest.cacheable_prefix_tokens
        )
        self.assertTrue(bundle_a.manifest.tokenizer_backend)

    def test_tiktoken_backend_is_primary_with_graceful_fallback(self):
        _load_backend.cache_clear()
        try:
            self.assertEqual(tokenizer_backend(), "tiktoken:cl100k_base")
            self.assertGreater(count_text_tokens("DevPilot 混合检索与上下文预算"), 0)

            # Simulate tiktoken failure and verify clean fallback without crashing.
            _load_backend.cache_clear()
            with mock.patch("tiktoken.get_encoding", side_effect=RuntimeError("offline")):
                fallback_name = tokenizer_backend()
                self.assertNotEqual(fallback_name, "tiktoken:cl100k_base")
                self.assertGreater(count_text_tokens("DevPilot fallback check"), 0)
        finally:
            _load_backend.cache_clear()

    def test_static_prefix_is_front_loaded_at_token_zero_and_invariant_across_requests(self):
        scope = _scope()
        now = time.time()
        m1 = MemoryRecord(
            id="m1",
            kind="user_preference",
            key="output_format",
            value="Markdown",
            scope="user",
            source_type="user_explicit",
            source_ref="t0",
            source_quote="报告使用 Markdown",
            version=1,
            created_at=now,
            updated_at=now,
        )
        m2 = MemoryRecord(
            id="m2",
            kind="project_fact",
            key="database",
            value="MySQL 8",
            scope="project",
            source_type="user_explicit",
            source_ref="t1",
            source_quote="数据库使用 MySQL 8",
            version=1,
            created_at=now,
            updated_at=now,
        )
        store = _FakeMemoryStore([m1, m2])
        manager = ContextManager(_settings(budget=4000), store, _FakeSnapshots())

        req1 = asyncio.run(
            manager.prepare(
                scope,
                "Developer",
                ProtectedContext(goal="排查订单超时问题", constraints=["只读操作；不得编造来源"]),
                memories=[m1],
                evidence=[{"source": "docs/a.md", "content": "doc A"}],
                extras={"timestamp": "2026-12-14T00:00:00Z"},
            )
        )
        req2 = asyncio.run(
            manager.prepare(
                scope,
                "Developer",
                ProtectedContext(goal="评审 PR #42 流式重连逻辑", constraints=["只读操作；不得编造来源"]),
                memories=[m2],
                evidence=[{"source": "docs/b.md", "content": "doc B completely different"}],
                extras={"timestamp": "2026-12-14T12:34:56Z"},
            )
        )
        other_role = asyncio.run(
            manager.prepare(
                scope,
                "Reviewer",
                ProtectedContext(goal="评审 PR #42 流式重连逻辑", constraints=["只读操作；不得编造来源"]),
                memories=[m2],
            )
        )

        # Static prefix must be key 0 and byte-identical from byte 0 across different requests of the same role.
        self.assertEqual(list(req1.payload.keys())[0], "static_prefix")
        self.assertEqual(list(req2.payload.keys())[0], "static_prefix")
        self.assertEqual(req1.payload["static_prefix"], req2.payload["static_prefix"])
        prefix_wire = json.dumps({"static_prefix": req1.payload["static_prefix"]}, ensure_ascii=False)[:-1]
        self.assertTrue(json.dumps(req1.payload, ensure_ascii=False).startswith(prefix_wire))
        self.assertTrue(json.dumps(req2.payload, ensure_ascii=False).startswith(prefix_wire))

        # prefix_hash must depend strictly on static role prefix, invariant to dynamic goal/memory/evidence/time.
        self.assertEqual(req1.manifest.prefix_hash, req2.manifest.prefix_hash)
        self.assertEqual(
            req1.manifest.cacheable_prefix_tokens, req2.manifest.cacheable_prefix_tokens
        )
        self.assertNotEqual(req1.manifest.prefix_hash, other_role.manifest.prefix_hash)

    def test_live_multi_turn_tool_observation_masking_folds_old_outputs_and_reduces_tokens(self):
        class _RecordingBase:
            id = "mock-dev"
            provider = "mock"

            def __init__(self):
                self.received_messages = []

            async def ainvoke(self, messages, **kwargs):
                self.received_messages = list(messages)
                return ModelResponse(role="assistant", content='{"summary":"done"}')

            def count_tokens(self, messages, tools=None, response_format=None):
                return sum(count_text_tokens(str(m.content or "")) for m in messages)

        class _GuardedModel(BudgetGuardMixin, _RecordingBase):
            pass

        bulky_tool_1 = json.dumps(
            {
                "evidence_id": "file:retry_worker.py:L1-L80",
                "path": "retry_worker.py",
                "content": "def dispatch_job(url, timeout=10):\n" + ("    # noisy verbose log line\n" * 80),
            },
            ensure_ascii=False,
        )
        bulky_tool_2 = json.dumps(
            {
                "evidence_id": "file:quota_guard.py:L1-L70",
                "path": "quota_guard.py",
                "content": "def reserve_tokens(limit, used, need):\n" + ("    # noisy verbose branch\n" * 75),
            },
            ensure_ascii=False,
        )
        recent_tool_3 = json.dumps({"evidence_id": "file:app.py:L1-L20", "content": "recent output 3"})
        recent_tool_4 = json.dumps({"evidence_id": "file:main.py:L1-L20", "content": "recent output 4"})

        messages = [
            Message(role="system", content="STATIC ROLE INSTRUCTIONS"),
            Message(role="user", content='{"static_prefix":{"role":"Developer"},"goal":"inspect"}'),
            Message(role="assistant", content="calling tool 1"),
            Message(role="tool", tool_name="read_file_lines", tool_call_id="c1", content=bulky_tool_1),
            Message(role="assistant", content="calling tool 2"),
            Message(role="tool", tool_name="grep_symbol", tool_call_id="c2", content=bulky_tool_2),
            Message(role="assistant", content="calling tool 3"),
            Message(role="tool", tool_name="find_references", tool_call_id="c3", content=recent_tool_3),
            Message(role="assistant", content="calling tool 4"),
            Message(role="tool", tool_name="git_diff_summary", tool_call_id="c4", content=recent_tool_4),
        ]

        unmasked_tokens = sum(count_text_tokens(str(m.content or "")) for m in messages)
        masked_preview, masked_count, saved_tokens = mask_tool_observations(messages)
        self.assertEqual(masked_count, 2)
        self.assertGreater(saved_tokens, 200)
        self.assertEqual(masked_preview[0].content, "STATIC ROLE INSTRUCTIONS")
        self.assertEqual(masked_preview[1].content, messages[1].content)

        model = _GuardedModel()
        model.input_budget = 4000
        asyncio.run(model.ainvoke(messages))

        sent = model.received_messages
        sent_tokens = sum(count_text_tokens(str(m.content or "")) for m in sent)
        self.assertLess(sent_tokens, unmasked_tokens)
        self.assertEqual(model.budget_checks[-1]["masked_tool_observations"], 2)
        self.assertGreater(model.budget_checks[-1]["masked_tokens_saved"], 200)

        folded_1 = json.loads(sent[3].content)
        self.assertTrue(folded_1["masked_observation"])
        self.assertEqual(folded_1["tool_name"], "read_file_lines")
        self.assertIn("file:retry_worker.py:L1-L80", folded_1["source_refs"])
        # Most recent 2 tool observations must stay verbatim.
        self.assertEqual(sent[7].content, recent_tool_3)
        self.assertEqual(sent[9].content, recent_tool_4)


class MemoryUpgradeTests(unittest.TestCase):
    def test_expanded_literal_declarations_and_negation_guard(self):
        scope = _scope()
        records, pending = literal_declarations(
            scope, "报告使用 JSON，回答使用中文，项目使用 Spring Boot，数据库使用 MySQL，向量库改用 Milvus"
        )
        self.assertEqual(pending, [])
        mapped = {(r.kind, r.key): r.value for r in records}
        self.assertEqual(
            mapped,
            {
                ("user_preference", "output_format"): "JSON",
                ("user_preference", "language"): "中文",
                ("project_fact", "framework"): "Spring Boot",
                ("project_fact", "database"): "MySQL",
                ("project_fact", "vector_store"): "Milvus",
            },
        )
        # Negations and questions must NOT be captured as literal facts
        neg_records, neg_pending = literal_declarations(scope, "不要使用 Milvus，是否使用 MySQL？")
        self.assertEqual(neg_records, [])
        self.assertEqual(len(neg_pending), 2)

    def test_conflict_resolution_canonicalizes_alias_and_semantic_conflicts(self):
        now = time.time()
        existing = [
            MemoryRecord(
                id="project_fact:vector_store",
                kind="project_fact",
                key="vector_store",
                value="LanceDB",
                scope="project",
                source_type="user_explicit",
                source_ref="t0",
                source_quote="向量库使用 LanceDB",
                version=1,
                created_at=now,
                updated_at=now,
            )
        ]
        incoming = [
            MemoryCandidate(
                kind="project_fact",
                key="vector_db",
                value="Milvus",
                scope="project",
                source_type="user_explicit",
                source_ref="t1",
                source_quote="向量库改用 Milvus",
            )
        ]
        resolved, conflicts = resolve_memory_conflicts(existing, incoming)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].reason, "key_alias")
        self.assertEqual(resolved[0].key, "vector_store")
        self.assertEqual(resolved[0].value, "Milvus")

    def test_hybrid_recall_pins_format_ranks_relevant_and_filters_irrelevant(self):
        now = time.time()
        scope = _scope()
        rec_fmt = MemoryRecord(
            id="m-fmt",
            kind="user_preference",
            key="output_format",
            value="Markdown",
            scope="user",
            source_type="user_explicit",
            source_ref="t0",
            source_quote="报告使用 Markdown",
            version=1,
            created_at=now - 86400 * 10,
            updated_at=now - 86400 * 10,
        )
        rec_vec = MemoryRecord(
            id="m-vec",
            kind="project_fact",
            key="vector_store",
            value="Milvus v3 incremental index",
            scope="project",
            source_type="user_explicit",
            source_ref="t0",
            source_quote="Milvus",
            version=1,
            created_at=now - 3600,
            updated_at=now - 3600,
        )
        rec_stale = MemoryRecord(
            id="m-stale",
            kind="project_fact",
            key="css_theme",
            value="dark slate palette",
            scope="project",
            source_type="user_explicit",
            source_ref="t0",
            source_quote="dark slate palette",
            version=1,
            created_at=now - 86400 * 90,
            updated_at=now - 86400 * 90,
        )
        store = _FakeMemoryStore([rec_fmt, rec_vec, rec_stale])

        def fake_embed(text: str):
            low = text.casefold()
            if "milvus" in low or "vector" in low or "检索" in low:
                return [1.0, 0.0]
            return [0.0, 1.0]

        svc = MemoryService(SimpleNamespace(memory_recall_limit=5, embedding_model="m", embedding_dimensions=2), store, embed_fn=fake_embed)
        recalled = asyncio.run(svc.recall(scope, "分析 Milvus 向量检索性能"))
        ids = [r.id for r in recalled]
        self.assertEqual(ids, ["m-fmt", "m-vec"])


if __name__ == "__main__":
    unittest.main()
