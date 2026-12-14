"""Unit tests for sliding-window circuit breaker, tiered cost estimation, and checkpoint TTL pruning."""

from __future__ import annotations

import asyncio
import unittest

from agno.models.message import Message
from agno.models.response import ModelResponse

from devpilot_engine.analysis.contracts import TaskScope
from devpilot_engine.analysis.model_router import (
    CircuitOpenError,
    ModelCircuitBreaker,
    ResilientRoutingMixin,
    aggregate_routing_telemetry,
    estimate_call_cost_usd,
)
from devpilot_engine.storage.checkpoints import InMemoryCheckpointStore, build_resume_key


class _Fake503(RuntimeError):
    status_code = 503


class _FlakyBase:
    id = "deepseek-reasoner"
    provider = "deepseek"

    def __init__(self, fail: bool = True, fail_after_chunks: int = 0):
        self.fail = fail
        self.fail_after_chunks = fail_after_chunks
        self.attempts = 0

    def _core(self, messages, **kwargs):
        self.attempts += 1
        if self.fail:
            raise _Fake503("upstream down")
        resp = ModelResponse(role="assistant", content="primary-recovered")
        resp.response_usage = {"input_tokens": 1000, "output_tokens": 500}
        return resp

    def invoke(self, messages, **kwargs):
        return self._core(messages, **kwargs)

    async def ainvoke(self, messages, **kwargs):
        return self._core(messages, **kwargs)

    async def ainvoke_stream(self, messages, **kwargs):
        self.attempts += 1
        if self.fail:
            for idx in range(self.fail_after_chunks):
                yield ModelResponse(role="assistant", content=f"partial-{idx}")
            raise _Fake503("upstream stream down")
        yield ModelResponse(role="assistant", content="primary-")
        last = ModelResponse(role="assistant", content="stream-recovered")
        last.response_usage = {"input_tokens": 1000, "output_tokens": 500}
        yield last


class _ResilientModel(ResilientRoutingMixin, _FlakyBase):
    pass


class _FallbackModel:
    id = "gpt-4o-mini"
    provider = "openai"

    def __init__(self):
        self.calls = 0

    def invoke(self, messages, **kwargs):
        self.calls += 1
        resp = ModelResponse(role="assistant", content="fallback-served")
        resp.response_usage = {"input_tokens": 1000, "output_tokens": 200}
        return resp

    async def ainvoke(self, messages, **kwargs):
        return self.invoke(messages, **kwargs)

    async def ainvoke_stream(self, messages, **kwargs):
        self.calls += 1
        yield ModelResponse(role="assistant", content="fallback-")
        last = ModelResponse(role="assistant", content="stream")
        last.response_usage = {"input_tokens": 1000, "output_tokens": 200}
        yield last


class CircuitBreakerAndCostTests(unittest.TestCase):
    def test_circuit_opens_short_circuits_to_fallback_and_recovers_after_half_open_probe(self):
        now = [100.0]
        breaker = ModelCircuitBreaker(
            failure_threshold=3,
            window_seconds=60.0,
            recovery_timeout_seconds=30.0,
            clock=lambda: now[0],
        )
        fallback = _FallbackModel()
        model = _ResilientModel(fail=True)
        model.route_role = "Reviewer"
        model.route_tier = "reasoning"
        model.route_max_retries = 2
        model.route_retry_base_seconds = 0.0
        model.circuit_breaker = breaker
        model.fallback_model_factory = lambda: fallback
        model.routing_events = []

        # Call 1 exhausts primary (3 failures == threshold) -> opens circuit and uses fallback.
        r1 = asyncio.run(model.ainvoke([Message(role="user", content="first")]))
        self.assertEqual(r1.content, "fallback-served")
        self.assertEqual(model.attempts, 3)
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "open")

        # Call 2 while OPEN -> short-circuits directly to fallback with ZERO new primary attempts!
        r2 = asyncio.run(model.ainvoke([Message(role="user", content="second")]))
        self.assertEqual(r2.content, "fallback-served")
        self.assertEqual(model.attempts, 3)  # No additional primary attempts!
        self.assertEqual(fallback.calls, 2)
        self.assertTrue(model.routing_events[-1]["circuit_short_circuited"])
        self.assertTrue(model.routing_events[-1]["fallback_used"])

        # Advance clock past recovery_timeout_seconds -> HALF_OPEN probe succeeds -> CLOSED!
        now[0] += 35.0
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "half_open")
        model.fail = False
        r3 = asyncio.run(model.ainvoke([Message(role="user", content="third")]))
        self.assertEqual(r3.content, "primary-recovered")
        self.assertEqual(model.attempts, 4)
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "closed")

        summary = aggregate_routing_telemetry(model.routing_events)
        self.assertEqual(summary["circuit_short_circuits"], 1)
        self.assertEqual(summary["fallback_count"], 2)
        self.assertGreater(summary["estimated_cost_usd"], 0.0)

    def test_open_circuit_without_fallback_raises_circuit_open_error_immediately(self):
        breaker = ModelCircuitBreaker(failure_threshold=1, window_seconds=60.0, recovery_timeout_seconds=60.0)
        breaker.record_transient_failure("deepseek", "deepseek-reasoner")
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "open")

        model = _ResilientModel(fail=True)
        model.circuit_breaker = breaker
        model.fallback_model_factory = None
        model.routing_events = []
        with self.assertRaises(CircuitOpenError):
            asyncio.run(model.ainvoke([Message(role="user", content="fail-fast")]))
        self.assertEqual(model.attempts, 0)
        self.assertTrue(model.routing_events[0]["circuit_short_circuited"])

    def test_tiered_cost_estimation(self):
        self.assertEqual(estimate_call_cost_usd("mock", "devpilot-offline-mock-fast", "fast", 10000, 2000), 0.0)
        fast_cost = estimate_call_cost_usd("deepseek", "deepseek-chat", "fast", 1_000_000, 1_000_000)
        reason_cost = estimate_call_cost_usd("deepseek", "deepseek-reasoner", "reasoning", 1_000_000, 1_000_000)
        self.assertAlmostEqual(fast_cost, 0.42, places=4)
        self.assertAlmostEqual(reason_cost, 2.74, places=4)
        self.assertGreater(reason_cost, fast_cost)

    def test_ainvoke_stream_circuit_opens_short_circuits_to_fallback_and_recovers(self):
        now = [200.0]
        breaker = ModelCircuitBreaker(
            failure_threshold=3,
            window_seconds=60.0,
            recovery_timeout_seconds=30.0,
            clock=lambda: now[0],
        )
        fallback = _FallbackModel()
        model = _ResilientModel(fail=True)
        model.route_role = "Reviewer"
        model.route_tier = "reasoning"
        model.route_max_retries = 2
        model.route_retry_base_seconds = 0.0
        model.circuit_breaker = breaker
        model.fallback_model_factory = lambda: fallback
        model.routing_events = []

        async def collect(prompt: str) -> str:
            parts: list[str] = []
            async for chunk in model.ainvoke_stream([Message(role="user", content=prompt)]):
                parts.append(str(chunk.content or ""))
            return "".join(parts)

        # Call 1 exhausts primary (3 failures == threshold) -> opens circuit and falls back.
        out1 = asyncio.run(collect("stream-1"))
        self.assertEqual(out1, "fallback-stream")
        self.assertEqual(model.attempts, 3)
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "open")
        self.assertTrue(model.routing_events[-1]["fallback_used"])
        self.assertFalse(model.routing_events[-1]["circuit_short_circuited"])

        # Call 2 while OPEN -> short-circuits directly to fallback with ZERO new primary attempts.
        out2 = asyncio.run(collect("stream-2"))
        self.assertEqual(out2, "fallback-stream")
        self.assertEqual(model.attempts, 3)
        self.assertEqual(fallback.calls, 2)
        self.assertTrue(model.routing_events[-1]["circuit_short_circuited"])
        self.assertTrue(model.routing_events[-1]["fallback_used"])

        # Advance past cooldown -> HALF_OPEN probe succeeds -> CLOSED.
        now[0] += 35.0
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "half_open")
        model.fail = False
        out3 = asyncio.run(collect("stream-3"))
        self.assertEqual(out3, "primary-stream-recovered")
        self.assertEqual(model.attempts, 4)
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "closed")

    def test_ainvoke_stream_open_circuit_without_fallback_raises_circuit_open_error(self):
        breaker = ModelCircuitBreaker(
            failure_threshold=1, window_seconds=60.0, recovery_timeout_seconds=60.0
        )
        breaker.record_transient_failure("deepseek", "deepseek-reasoner")

        model = _ResilientModel(fail=True)
        model.circuit_breaker = breaker
        model.fallback_model_factory = None
        model.routing_events = []

        async def collect() -> list[str]:
            return [
                str(chunk.content or "")
                async for chunk in model.ainvoke_stream([Message(role="user", content="fail-fast")])
            ]

        with self.assertRaises(CircuitOpenError):
            asyncio.run(collect())
        self.assertEqual(model.attempts, 0)
        self.assertTrue(model.routing_events[0]["circuit_short_circuited"])
        self.assertEqual(model.routing_events[0]["status"], "failed")

    def test_ainvoke_stream_mid_stream_failure_records_breaker_without_duplicating_chunks(self):
        breaker = ModelCircuitBreaker(
            failure_threshold=2, window_seconds=60.0, recovery_timeout_seconds=60.0
        )
        fallback = _FallbackModel()
        model = _ResilientModel(fail=True, fail_after_chunks=1)
        model.route_max_retries = 2
        model.route_retry_base_seconds = 0.0
        model.circuit_breaker = breaker
        model.fallback_model_factory = lambda: fallback
        model.routing_events = []

        async def collect_partial() -> list[str]:
            seen: list[str] = []
            try:
                async for chunk in model.ainvoke_stream([Message(role="user", content="mid")]):
                    seen.append(str(chunk.content or ""))
            except _Fake503:
                return seen
            self.fail("Expected _Fake503 mid-stream error")

        seen1 = asyncio.run(collect_partial())
        seen2 = asyncio.run(collect_partial())
        self.assertEqual(seen1, ["partial-0"])
        self.assertEqual(seen2, ["partial-0"])
        self.assertEqual(fallback.calls, 0)
        self.assertEqual(breaker.state_of("deepseek", "deepseek-reasoner"), "open")


class CheckpointTtlPruneTests(unittest.TestCase):
    def test_prune_removes_old_succeeded_and_stale_failed_but_keeps_recent_failed(self):
        now = [1_000_000.0]
        store = InMemoryCheckpointStore(clock=lambda: now[0])

        def save_case(exec_id: str, state: str, age_hours: float):
            now[0] = 1_000_000.0 - age_hours * 3600.0
            scope = TaskScope(
                tenant_id="t1", user_id="u1", project_id="p1", session_id="s1", task_id=exec_id
            )
            key = build_resume_key(scope, f"goal-{exec_id}")
            store.save(scope, "EvidenceMerged", 2, key, "fp", {"goal": f"goal-{exec_id}"})
            store.set_execution_state(exec_id, state)
            return scope, key

        save_case("exec-succ-old", "SUCCEEDED", age_hours=30)
        save_case("exec-succ-fresh", "SUCCEEDED", age_hours=2)
        save_case("exec-fail-stale", "FAILED", age_hours=8 * 24)
        recent_scope, recent_key = save_case("exec-fail-recent", "FAILED", age_hours=12)

        now[0] = 1_000_000.0
        removed = store.prune_expired(completed_retention_hours=24, failed_retention_days=7)
        self.assertEqual(removed, 2)  # exec-succ-old + exec-fail-stale removed

        # Recent FAILED checkpoint is still intact and resumable!
        loaded = store.load_latest(recent_scope, recent_key, "fp", "exec-new")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.execution_id, "exec-fail-recent")


if __name__ == "__main__":
    unittest.main()
