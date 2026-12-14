"""Unit tests for Phase 3: tiered model routing/resilience, coalesced streaming, and checkpoints."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agno.models.message import Message
from agno.models.response import ModelResponse

from devpilot_engine.analysis.config import Settings
from devpilot_engine.analysis.context.manager import ContextManager
from devpilot_engine.analysis.context.model_guard import ContextBudgetExceeded
from devpilot_engine.analysis.contracts import TaskScope
from devpilot_engine.analysis.history import HistoryService
from devpilot_engine.analysis.memory.service import MemoryService
from devpilot_engine.analysis.model_router import (
    ResilientRoutingMixin,
    aggregate_routing_telemetry,
    compute_backoff_seconds,
    extract_retry_after_seconds,
    is_transient_error,
    resolve_route,
)
from devpilot_engine.analysis.models import make_model
from devpilot_engine.analysis.streaming import (
    DeltaCoalescer,
    format_report_stream_markdown,
    stream_model_deltas,
    stream_text_chunks,
)
from devpilot_engine.analysis.workflow import build_workflow
from devpilot_engine.runtime.analysis import build_resume_meta
from devpilot_engine.storage.checkpoints import InMemoryCheckpointStore, build_resume_key


def _make_settings(root: Path, **overrides) -> Settings:
    docs = root / "docs"
    vectors = root / "vectors"
    docs.mkdir(parents=True, exist_ok=True)
    vectors.mkdir(parents=True, exist_ok=True)
    base = dict(
        model_provider="mock",
        model_id="deepseek-reasoner",
        workspace_root=root,
        knowledge_dir=docs,
        vector_dir=vectors,
        execution_guard=lambda role: f"call-{role}",
        provider_recorder=lambda *args, **kwargs: None,
    )
    base.update(overrides)
    return Settings(**base)


class FakeHttpError(RuntimeError):
    def __init__(self, status_code: int, message: str = "err", headers: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.headers = headers or {}


class FlakyPrimaryBase:
    id = "primary-deepseek"
    provider = "deepseek"

    def __init__(self, failures: list[Exception], response: ModelResponse):
        self._failures = list(failures)
        self._response = response
        self.attempts = 0

    def _core(self, messages, **kwargs):
        self.attempts += 1
        if self._failures:
            raise self._failures.pop(0)
        return self._response

    def invoke(self, messages, **kwargs):
        return self._core(messages, **kwargs)

    async def ainvoke(self, messages, **kwargs):
        return self._core(messages, **kwargs)


class ResilientFlakyModel(ResilientRoutingMixin, FlakyPrimaryBase):
    pass


class FallbackStub:
    id = "fallback-openai"
    provider = "openai"

    def __init__(self, text: str = "fallback-ok"):
        self.text = text
        self.calls = 0

    def invoke(self, messages, **kwargs):
        self.calls += 1
        return ModelResponse(role="assistant", content=self.text)

    async def ainvoke(self, messages, **kwargs):
        return self.invoke(messages, **kwargs)


class ModelRouterTests(unittest.TestCase):
    def test_role_based_fast_and_reasoning_tier_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = _make_settings(
                Path(tmp),
                model_provider="deepseek",
                model_id="deepseek-reasoner",
                fast_model_provider="deepseek",
                fast_model_id="deepseek-chat",
                fallback_model_provider="openai",
                fallback_model_id="gpt-4o-mini",
            )
            planner_route = resolve_route(settings, "Planner")
            memory_route = resolve_route(settings, "MemoryCapture")
            reviewer_route = resolve_route(settings, "Reviewer")
            dev_route = resolve_route(settings, "Developer")

            self.assertEqual(planner_route.tier, "fast")
            self.assertEqual(planner_route.primary.model_id, "deepseek-chat")
            self.assertEqual(memory_route.tier, "fast")
            self.assertEqual(memory_route.primary.model_id, "deepseek-chat")
            self.assertEqual(reviewer_route.tier, "reasoning")
            self.assertEqual(reviewer_route.primary.model_id, "deepseek-reasoner")
            self.assertEqual(dev_route.tier, "reasoning")
            self.assertIsNotNone(reviewer_route.fallback)
            self.assertEqual(reviewer_route.fallback.provider, "openai")
            self.assertEqual(reviewer_route.fallback.model_id, "gpt-4o-mini")

    def test_retry_after_and_exponential_backoff_on_429(self):
        slept: list[float] = []
        err_429 = FakeHttpError(429, "rate limit", headers={"Retry-After": "1.25"})
        self.assertTrue(is_transient_error(err_429))
        self.assertEqual(extract_retry_after_seconds(err_429), 1.25)
        self.assertEqual(compute_backoff_seconds(0, 0.5, 8.0, 1.25), 1.25)
        self.assertEqual(compute_backoff_seconds(2, 0.5, 8.0, None), 2.0)

        model = ResilientFlakyModel(
            failures=[err_429],
            response=ModelResponse(role="assistant", content="recovered"),
        )
        model.route_role = "Reviewer"
        model.route_tier = "reasoning"
        model.route_max_retries = 2
        model.route_retry_base_seconds = 0.25
        model.route_retry_max_seconds = 4.0
        model.routing_events = []

        async def fake_sleep(delay: float):
            slept.append(delay)

        model._sleep_async = fake_sleep
        res = asyncio.run(model.ainvoke([Message(role="user", content="hi")]))
        self.assertEqual(res.content, "recovered")
        self.assertEqual(model.attempts, 2)
        self.assertEqual(slept, [1.25])
        self.assertEqual(model.routing_events[0]["retries"], 1)
        self.assertFalse(model.routing_events[0]["fallback_used"])
        self.assertEqual(model.routing_events[0]["status"], "ok")

    def test_fallback_model_activates_after_primary_exhausts_503(self):
        fallback = FallbackStub("fallback-answer")
        model = ResilientFlakyModel(
            failures=[FakeHttpError(503), FakeHttpError(503), FakeHttpError(503)],
            response=ModelResponse(role="assistant", content="unreachable"),
        )
        model.route_role = "Developer"
        model.route_tier = "reasoning"
        model.route_max_retries = 2
        model.route_retry_base_seconds = 0.0
        model.routing_events = []
        model.fallback_model_factory = lambda: fallback

        res = asyncio.run(model.ainvoke([Message(role="user", content="hi")]))
        self.assertEqual(res.content, "fallback-answer")
        self.assertEqual(model.attempts, 3)
        self.assertEqual(fallback.calls, 1)
        summary = aggregate_routing_telemetry(model.routing_events)
        self.assertEqual(summary["fallback_count"], 1)
        self.assertEqual(summary["retries_total"], 2)
        self.assertEqual(summary["tiers"]["fallback"], 1)

    def test_non_retryable_errors_fail_immediately_without_fallback(self):
        fallback = FallbackStub("should-not-run")
        for fatal in (FakeHttpError(401, "unauthorized"), ContextBudgetExceeded("too big")):
            model = ResilientFlakyModel(
                failures=[fatal],
                response=ModelResponse(role="assistant", content="unreachable"),
            )
            model.route_role = "Planner"
            model.route_tier = "fast"
            model.route_max_retries = 3
            model.route_retry_base_seconds = 0.0
            model.routing_events = []
            model.fallback_model_factory = lambda: fallback
            with self.assertRaises(type(fatal)):
                asyncio.run(model.ainvoke([Message(role="user", content="hi")]))
            self.assertEqual(model.attempts, 1)
            self.assertEqual(fallback.calls, 0)
            self.assertEqual(model.routing_events[0]["status"], "failed")


class StreamingTests(unittest.TestCase):
    def test_delta_coalescer_batches_tokens_and_marks_final(self):
        emitted: list[tuple[str, int, bool]] = []
        coalescer = DeltaCoalescer(
            lambda delta, idx, final: emitted.append((delta, idx, final)),
            chunk_chars=30,
            flush_interval_ms=60000,
        )
        source = "DevPilot streaming test: " + ("hello world " * 10)
        count = stream_text_chunks(source, coalescer, piece_size=7)
        self.assertEqual(count, len(emitted))
        self.assertGreater(len(emitted), 2)
        self.assertLess(len(emitted), 10)
        self.assertEqual("".join(chunk for chunk, _, _ in emitted), source)
        self.assertEqual([idx for _, idx, _ in emitted], list(range(len(emitted))))
        self.assertTrue(all(not final for _, _, final in emitted[:-1]))
        self.assertTrue(emitted[-1][2])

    def test_async_model_stream_records_ttft_and_streams_deltas(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = _make_settings(Path(tmp))
            model = make_model(settings, "Reviewer")
            payload = json.dumps(
                {
                    "goal": "分析登录超时问题",
                    "documents": [
                        {
                            "source": "doc:auth.md",
                            "evidence_id": "doc:auth.md#c1",
                            "content": "登录超时由重试退避缺失导致，需要增加上限与抖动。" * 6,
                        }
                    ],
                    "snapshot": {"mode": "mock", "commits": [], "issues": []},
                },
                ensure_ascii=False,
            )
            emitted: list[tuple[str, int, bool]] = []
            coalescer = DeltaCoalescer(
                lambda delta, idx, final: emitted.append((delta, idx, final)),
                chunk_chars=60,
                flush_interval_ms=60000,
            )
            assembled = asyncio.run(
                stream_model_deltas(model, [Message(role="user", content=payload)], coalescer)
            )
            self.assertTrue(assembled)
            self.assertEqual("".join(d for d, _, _ in emitted), assembled)
            self.assertTrue(emitted[-1][2])
            self.assertEqual(len(model.routing_events), 1)
            self.assertGreaterEqual(model.routing_events[0]["ttft_ms"], 0.0)

    def test_format_report_stream_markdown(self):
        md = format_report_stream_markdown(
            {
                "outcome": "completed",
                "issues": [
                    {
                        "title": "连接池耗尽",
                        "recommendation": "增加超时与上限。",
                        "evidence": ["doc:db.md#c1"],
                    }
                ],
                "limitations": ["仅基于本地文档"],
            }
        )
        self.assertIn("## 连接池耗尽", md)
        self.assertIn("依据：doc:db.md#c1", md)
        self.assertIn("## 限制与说明", md)


class _InMemoryMemoryStore:
    def __init__(self):
        self._items = []

    def list(self, scope: TaskScope):
        return [
            item
            for item_scope, item in self._items
            if (item_scope.tenant_id, item_scope.project_id) == (scope.tenant_id, scope.project_id)
        ]

    def upsert(self, scope: TaskScope, candidate):
        return None


class _InMemorySnapshots:
    def save(self, scope, bundle):
        return "snap-bundle"


class _CaptureSink:
    def __init__(self):
        self.events: list[tuple[str, str, dict]] = []

    def emit(self, scope, stage, event, **values):
        self.events.append((stage, event, values))


class _StaticKnowledge:
    def search(self, query: str):
        return [
            {
                "source": "docs/retry.md",
                "evidence_id": "docs/retry.md#c1",
                "project_id": "proj-1",
                "content_hash": "a" * 64,
                "content": "重试策略必须使用指数退避并限制最大重试次数，避免雪崩。",
            }
        ]


class CheckpointResumeTests(unittest.TestCase):
    def test_checkpoint_store_isolation_and_state_gating(self):
        store = InMemoryCheckpointStore()
        scope_a = TaskScope(
            tenant_id="t1", user_id="u1", project_id="p1", session_id="s1", task_id="exec-1"
        )
        key = build_resume_key(
            scope_a, "分析重试策略", config_version="v1", knowledge_version="kv1"
        )
        store.save(scope_a, "EvidenceMerged", 2, key, "fp-1", {"goal": "分析重试策略"})

        # Succeeded execution must NEVER be resumed as crash recovery.
        store.set_execution_state("exec-1", "SUCCEEDED")
        next_scope = TaskScope(
            tenant_id="t1", user_id="u1", project_id="p1", session_id="s1", task_id="exec-2"
        )
        self.assertIsNone(store.load_latest(next_scope, key, "fp-1", "exec-2"))

        # Failed execution with exact matching scope/key/fingerprint IS resumed.
        store.set_execution_state("exec-1", "FAILED")
        loaded = store.load_latest(next_scope, key, "fp-1", "exec-2")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.step_name, "EvidenceMerged")

        # Stale memory fingerprint or different tenant must invalidate checkpoint.
        self.assertIsNone(store.load_latest(next_scope, key, "fp-changed", "exec-2"))
        other_tenant = TaskScope(
            tenant_id="t2", user_id="u1", project_id="p1", session_id="s1", task_id="exec-3"
        )
        self.assertIsNone(store.load_latest(other_tenant, key, "fp-1", "exec-3"))

    def test_workflow_resumes_from_merged_checkpoint_skipping_planner_and_research(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            admitted_roles: list[str] = []
            settings = _make_settings(
                root,
                execution_guard=lambda role: (admitted_roles.append(role), f"call-{role}")[1],
            )
            store = _InMemoryMemoryStore()
            contexts = ContextManager(settings, store, _InMemorySnapshots())
            history = HistoryService(store)
            checkpoints = InMemoryCheckpointStore()
            sink = _CaptureSink()
            deps = SimpleNamespace(
                db=None,
                tenant_id="tenant-1",
                user_id="user-1",
                project_id="proj-1",
                project=SimpleNamespace(github_repository=""),
                memory=MemoryService(settings, store),
                history=history,
                contexts=contexts,
                sink=sink,
                knowledge=_StaticKnowledge(),
                guard=SimpleNamespace(check=lambda: None),
                checkpoints=checkpoints,
                resume_meta={"config_version": "cfg-1", "knowledge_version": "kv-1"},
            )

            # Seed an EvidenceMerged checkpoint from a prior FAILED execution.
            prior_scope = TaskScope(
                tenant_id="tenant-1",
                user_id="user-1",
                project_id="proj-1",
                session_id="sess-cp",
                task_id="exec-failed-1",
            )
            goal = "总结知识库中的重试策略"
            rkey = build_resume_key(
                prior_scope, goal, config_version="cfg-1", knowledge_version="kv-1"
            )
            fp = contexts.fingerprint(prior_scope)
            checkpoints.save(
                prior_scope,
                "EvidenceMerged",
                2,
                rkey,
                fp,
                {
                    "goal": goal,
                    "route": "knowledge_only",
                    "plan": {
                        "route": "knowledge_only",
                        "reason": "Seeded checkpoint plan",
                        "need_knowledge": True,
                        "need_repository": False,
                        "actions": ["search_knowledge", "review"],
                        "dependencies": {"review": ["search_knowledge"]},
                        "acceptance_criteria": ["Only cite collected sources"],
                        "max_evidence_rounds": 1,
                    },
                    "trace": ["Planner", "Research"],
                    "tools": ["search_project_knowledge"],
                    "scope": prior_scope.model_dump(),
                    "continuation_of": None,
                    "preferences": [],
                    "memory_refs": [],
                    "project_facts": [],
                    "context_manifest": {},
                    "documents": _StaticKnowledge().search(goal),
                    "snapshot": {"mode": "none", "commits": [], "issues": []},
                    "file_evidence": {},
                    "code_evidence": [],
                    "security_alerts": [],
                    "review_rounds": 0,
                    "supplemental_rounds": 0,
                    "routing_events": [],
                },
            )
            checkpoints.set_execution_state("exec-failed-1", "FAILED")

            workflow = build_workflow(settings, dependencies=deps)
            result = asyncio.run(
                workflow.arun(goal, user_id="user-1", session_id="sess-cp", run_id="exec-resumed-2")
            )
            report = result.content
            self.assertEqual(report["outcome"], "completed")
            self.assertTrue(report["task_completed"])
            # Planner and Research were skipped; only Reviewer (+ EvidenceVerifier) executed!
            self.assertNotIn("Planner", admitted_roles)
            self.assertNotIn("Research", admitted_roles)
            self.assertIn("Reviewer", admitted_roles)
            self.assertTrue(report["checkpoint_recovery"]["resumed"])
            self.assertEqual(report["checkpoint_recovery"]["from_step"], "EvidenceMerged")
            self.assertEqual(
                report["checkpoint_recovery"]["skipped_steps"], ["Planner", "Research"]
            )
            self.assertGreaterEqual(report["model_routing"]["total_calls"], 1)
            delta_events = [item for item in sink.events if item[1] == "output_delta"]
            self.assertGreaterEqual(len(delta_events), 1)
            self.assertTrue(delta_events[-1][2]["is_final"])
            restored_events = [item for item in sink.events if item[1] == "checkpoint_restored"]
            self.assertEqual(len(restored_events), 1)

    def test_build_resume_meta_reads_project_config_version_and_invalidates_stale_checkpoint(self):
        command = {
            "payload": {
                "project_config_version": 2,
                "knowledge_version": "kv-2",
                "repository_ref": "acme/devpilot",
            }
        }
        meta = build_resume_meta(command, {"config_version": 2})
        self.assertEqual(meta["config_version"], "2")
        self.assertEqual(meta["knowledge_version"], "kv-2")
        self.assertEqual(meta["repository_ref"], "acme/devpilot")

        fallback_meta = build_resume_meta({"payload": {}}, {"config_version": 7})
        self.assertEqual(fallback_meta["config_version"], "7")

        scope = TaskScope(
            tenant_id="tenant-1",
            user_id="user-1",
            project_id="proj-1",
            session_id="sess-cfg",
            task_id="exec-cfg-1",
        )
        key_v1 = build_resume_key(
            scope,
            "总结重试策略",
            config_version=build_resume_meta({"payload": {"project_config_version": 1}})["config_version"],
            knowledge_version="kv-1",
        )
        key_v2 = build_resume_key(
            scope,
            "总结重试策略",
            config_version=build_resume_meta({"payload": {"project_config_version": 2}})["config_version"],
            knowledge_version="kv-1",
        )
        self.assertNotEqual(key_v1, key_v2)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = _make_settings(root)
            store = _InMemoryMemoryStore()
            contexts = ContextManager(settings, store, _InMemorySnapshots())
            history = HistoryService(store)
            checkpoints = InMemoryCheckpointStore()
            sink = _CaptureSink()
            goal = "总结知识库中的重试策略"

            prior_meta = build_resume_meta(
                {"payload": {"project_config_version": 1, "knowledge_version": "kv-1"}}
            )
            rkey_v1 = build_resume_key(
                scope,
                goal,
                config_version=prior_meta["config_version"],
                knowledge_version=prior_meta["knowledge_version"],
            )
            checkpoints.save(
                scope,
                "EvidenceMerged",
                2,
                rkey_v1,
                contexts.fingerprint(scope),
                {
                    "goal": goal,
                    "route": "knowledge_only",
                    "plan": {
                        "route": "knowledge_only",
                        "reason": "Seeded v1 plan",
                        "need_knowledge": True,
                        "need_repository": False,
                        "actions": ["search_knowledge", "review"],
                        "dependencies": {"review": ["search_knowledge"]},
                        "acceptance_criteria": ["Only cite collected sources"],
                        "max_evidence_rounds": 1,
                    },
                    "trace": ["Planner", "Research"],
                    "tools": ["search_project_knowledge"],
                    "scope": scope.model_dump(),
                    "continuation_of": None,
                    "preferences": [],
                    "memory_refs": [],
                    "project_facts": [],
                    "context_manifest": {},
                    "documents": _StaticKnowledge().search(goal),
                    "snapshot": {"mode": "none", "commits": [], "issues": []},
                    "file_evidence": {},
                    "code_evidence": [],
                    "security_alerts": [],
                    "review_rounds": 0,
                    "supplemental_rounds": 0,
                    "routing_events": [],
                },
            )
            checkpoints.set_execution_state("exec-cfg-1", "FAILED")

            # Bumping project_config_version from 1 -> 2 must invalidate the old checkpoint.
            deps_v2 = SimpleNamespace(
                db=None,
                tenant_id="tenant-1",
                user_id="user-1",
                project_id="proj-1",
                project=SimpleNamespace(github_repository=""),
                memory=MemoryService(settings, store),
                history=history,
                contexts=contexts,
                sink=sink,
                knowledge=_StaticKnowledge(),
                guard=SimpleNamespace(check=lambda: None),
                checkpoints=checkpoints,
                resume_meta=build_resume_meta(
                    {"payload": {"project_config_version": 2, "knowledge_version": "kv-1"}}
                ),
            )
            wf_v2 = build_workflow(settings, dependencies=deps_v2)
            res_v2 = asyncio.run(
                wf_v2.arun(goal, user_id="user-1", session_id="sess-cfg", run_id="exec-cfg-2")
            )
            self.assertFalse(res_v2.content["checkpoint_recovery"]["resumed"])

            # Matching project_config_version=1 still resumes cleanly.
            deps_v1 = SimpleNamespace(
                **{
                    **deps_v2.__dict__,
                    "resume_meta": prior_meta,
                }
            )
            wf_v1 = build_workflow(settings, dependencies=deps_v1)
            res_v1 = asyncio.run(
                wf_v1.arun(goal, user_id="user-1", session_id="sess-cfg", run_id="exec-cfg-3")
            )
            self.assertTrue(res_v1.content["checkpoint_recovery"]["resumed"])


if __name__ == "__main__":
    unittest.main()
