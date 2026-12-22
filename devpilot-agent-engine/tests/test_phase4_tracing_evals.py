"""Unit tests for Phase 4: OpenInference OTLP/JSONL tracing and EvalOps regression harness."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import httpx

from devpilot_engine.analysis.tracing import (
    ExecutionTracer,
    OtlpHttpJsonSpanExporter,
    bind_traceparent,
    build_otlp_payload,
    current_trace_context,
    parse_traceparent,
    sanitize_trace_value,
)
from devpilot_engine.evals.runner import default_dataset_path, run_evaluation
from devpilot_engine.evals.scorers import check_regression, render_markdown_scorecard


class TracingTests(unittest.TestCase):
    def test_nested_w3c_spans_and_credential_redaction(self):
        tracer = ExecutionTracer(
            trace_id="app-trace-1",
            tenant_id="tenant-a",
            project_id="proj-a",
            task_id="task-1",
            execution_id="exec-1",
            exporter_mode="memory",
        )
        with tracer.span(
            "workflow.root",
            kind="CHAIN",
            attributes={"secret_probe": "Bearer abcdefghijklmnop123456 and sk-secretvalue123456789"},
        ):
            with tracer.span("agent.Planner", kind="AGENT", attributes={"devpilot.model.tier": "fast"}):
                pass
            with self.assertRaises(RuntimeError):
                with tracer.span("tool.fail", kind="TOOL"):
                    raise RuntimeError("boom")

        summary = tracer.summary()
        self.assertEqual(len(summary["otel_trace_id"]), 32)
        self.assertEqual(summary["span_count"], 3)
        self.assertEqual(summary["span_kinds"]["CHAIN"], 1)
        self.assertEqual(summary["span_kinds"]["AGENT"], 1)
        self.assertEqual(summary["span_kinds"]["TOOL"], 1)

        records = tracer.records
        by_name = {r["name"]: r for r in records}
        self.assertIsNone(by_name["workflow.root"]["parent_span_id"])
        self.assertEqual(
            by_name["agent.Planner"]["parent_span_id"], by_name["workflow.root"]["span_id"]
        )
        self.assertEqual(by_name["tool.fail"]["status"], "ERROR")
        self.assertEqual(by_name["tool.fail"]["attributes"]["error.type"], "RuntimeError")

        redacted = by_name["workflow.root"]["attributes"]["secret_probe"]
        self.assertNotIn("sk-secretvalue123456789", redacted)
        self.assertNotIn("abcdefghijklmnop123456", redacted)
        self.assertIn("[REDACTED_SECRET]", redacted)
        self.assertEqual(
            sanitize_trace_value("ghp_1234567890abcdefghij"), "[REDACTED_SECRET]"
        )
        tracer.close()

    def test_otlp_http_json_export_and_graceful_collector_failure(self):
        captured: list[dict] = []

        def ok_handler(request: httpx.Request) -> httpx.Response:
            captured.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"partialSuccess": {}})

        tracer = ExecutionTracer(
            trace_id="app-trace-otlp",
            tenant_id="t1",
            project_id="p1",
            task_id="task-2",
            execution_id="exec-2",
            exporter_mode="otlp_http",
            otlp_endpoint="http://phoenix.local:6006/v1/traces",
            transport=httpx.MockTransport(ok_handler),
        )
        with tracer.span("workflow.otlp", kind="CHAIN"):
            with tracer.span("tool.search_project_knowledge", kind="RETRIEVER"):
                pass
        tracer.close()

        self.assertEqual(len(captured), 1)
        resource_spans = captured[0]["resourceSpans"]
        self.assertEqual(len(resource_spans), 1)
        spans = resource_spans[0]["scopeSpans"][0]["spans"]
        self.assertEqual(len(spans), 2)
        self.assertTrue(all(len(s["traceId"]) == 32 and len(s["spanId"]) == 16 for s in spans))

        # Collector 503 must return False without raising into workflow execution.
        failing_exporter = OtlpHttpJsonSpanExporter(
            "http://phoenix.local:6006/v1/traces",
            transport=httpx.MockTransport(lambda req: httpx.Response(503)),
        )
        self.assertFalse(failing_exporter.export(tracer._spans))
        payload = build_otlp_payload(tracer._spans, "devpilot-agent-engine")
        self.assertIn("resourceSpans", payload)

    def test_jsonl_exporter_writes_redacted_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "traces.jsonl"
            tracer = ExecutionTracer(
                trace_id="app-trace-jsonl",
                tenant_id="t1",
                project_id="p1",
                task_id="task-3",
                execution_id="exec-3",
                exporter_mode="jsonl",
                jsonl_path=out,
            )
            with tracer.span("workflow.jsonl", kind="CHAIN"):
                pass
            tracer.close()
            lines = out.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            parsed = json.loads(lines[0])
            self.assertEqual(parsed["name"], "workflow.jsonl")
            self.assertEqual(parsed["openinference_kind"], "CHAIN")

    def test_w3c_traceparent_parsing_binding_and_otlp_parent_span_linkage(self):
        trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
        parent_span = "00f067aa0ba902b7"
        header = f"00-{trace_id}-{parent_span}-01"

        self.assertEqual(parse_traceparent(header), (trace_id, parent_span, "01"))
        self.assertEqual(parse_traceparent(header.encode("utf-8")), (trace_id, parent_span, "01"))
        self.assertIsNone(parse_traceparent(f"00-{'0'*32}-{parent_span}-01"))
        self.assertIsNone(parse_traceparent(f"00-{trace_id}-{'0'*16}-01"))
        self.assertIsNone(parse_traceparent("invalid"))

        captured: list[dict] = []
        with bind_traceparent(header):
            self.assertEqual(current_trace_context(), (trace_id, parent_span, "01"))
            tracer = ExecutionTracer(
                trace_id=f"trace-{trace_id}",
                tenant_id="t1",
                project_id="p1",
                task_id="task-tp",
                execution_id="exec-tp",
                exporter_mode="otlp_http",
                otlp_endpoint="http://phoenix.local:6006/v1/traces",
                transport=httpx.MockTransport(
                    lambda req: (
                        captured.append(json.loads(req.content.decode("utf-8"))),
                        httpx.Response(200, json={}),
                    )[1]
                ),
            )
            with tracer.span("workflow.devpilot_analysis", kind="CHAIN"):
                with tracer.span("agent.Planner", kind="AGENT"):
                    pass
            summary = tracer.summary()
            tracer.close()

        self.assertEqual(current_trace_context(), (None, None, "01"))
        self.assertEqual(summary["otel_trace_id"], trace_id)
        self.assertEqual(summary["parent_span_id"], parent_span)

        spans = captured[0]["resourceSpans"][0]["scopeSpans"][0]["spans"]
        by_name = {s["name"]: s for s in spans}
        self.assertEqual(by_name["workflow.devpilot_analysis"]["traceId"], trace_id)
        self.assertEqual(by_name["workflow.devpilot_analysis"]["parentSpanId"], parent_span)
        self.assertEqual(by_name["agent.Planner"]["traceId"], trace_id)
        self.assertEqual(
            by_name["agent.Planner"]["parentSpanId"],
            by_name["workflow.devpilot_analysis"]["spanId"],
        )

    def test_fastapi_traceparent_middleware_binds_context_and_echoes_trace_id(self):
        from devpilot_engine.app import app

        trace_id = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
        parent_span = "1234567890abcdef"
        inbound = f"00-{trace_id}-{parent_span}-01"
        observed: list[tuple] = []

        original_live = app.router.routes

        async def _probe():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/health/live", headers={"traceparent": inbound})
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.headers.get("traceparent"), inbound)

                # Also verify contextvars propagate into sync threadpool handlers via middleware.
                @app.get("/_test_trace_probe")
                def _trace_probe():
                    ctx = current_trace_context()
                    observed.append(ctx)
                    return {"trace_id": ctx[0], "parent_span_id": ctx[1]}

                try:
                    resp2 = await client.get("/_test_trace_probe", headers={"traceparent": inbound})
                    self.assertEqual(resp2.status_code, 200)
                    self.assertEqual(
                        resp2.json(),
                        {"trace_id": trace_id, "parent_span_id": parent_span},
                    )
                finally:
                    app.router.routes[:] = [
                        r for r in original_live if getattr(r, "path", None) != "/_test_trace_probe"
                    ]

        asyncio.run(_probe())
        self.assertEqual(observed, [(trace_id, parent_span, "01")])

    def test_rabbitmq_consumer_binds_traceparent_propagates_to_repository_and_preserves_on_retry(self):
        from devpilot_engine.messaging import consumer

        trace_id = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"
        parent_span = "fedcba0987654321"
        inbound = f"00-{trace_id}-{parent_span}-01"
        command = {
            "execution_id": "exec-amqp-1",
            "trace_id": f"trace-{trace_id}",
            "message_id": "msg-amqp-1",
        }
        seen_auth_ctx: list[tuple] = []
        accepted: list[tuple] = []

        class _FakeChannel:
            def __init__(self, fail_auth: bool = False):
                self.acked = []
                self.published = []
                self.fail_auth = fail_auth

            def confirm_delivery(self):
                pass

            def basic_get(self, queue, auto_ack=False):
                method = SimpleNamespace(delivery_tag=7)
                props = SimpleNamespace(
                    message_id="msg-amqp-1",
                    headers={"traceparent": inbound.encode("utf-8")},
                )
                return method, props, json.dumps(command).encode("utf-8")

            def basic_ack(self, tag):
                self.acked.append(tag)

            def basic_nack(self, tag, requeue=False):
                raise AssertionError("Unexpected nack")

            def basic_publish(self, exchange, routing_key, body, properties, mandatory=False):
                self.published.append((exchange, routing_key, properties.headers))

        class _FakeRepo:
            validator = SimpleNamespace(validate=lambda kind, wire: json.loads(wire.decode("utf-8")))

            def get(self, execution_id):
                return None

            def accept(self, cmd, traceparent=None):
                accepted.append((cmd["execution_id"], traceparent, current_trace_context()))
                return "ACCEPTED"

        ch_ok = _FakeChannel()

        @contextmanager
        def _fake_broker_ok():
            yield SimpleNamespace(channel=lambda: ch_ok)

        with (
            mock.patch.object(consumer, "broker", _fake_broker_ok),
            mock.patch.object(
                consumer, "authorize", side_effect=lambda cmd: seen_auth_ctx.append(current_trace_context())
            ),
        ):
            self.assertTrue(consumer.consume(_FakeRepo()))

        self.assertEqual(ch_ok.acked, [7])
        self.assertEqual(seen_auth_ctx, [(trace_id, parent_span, "01")])
        self.assertEqual(accepted, [("exec-amqp-1", inbound, (trace_id, parent_span, "01"))])

        # Verify transient retry preserves traceparent header on devpilot.retry publish.
        ch_retry = _FakeChannel()

        @contextmanager
        def _fake_broker_retry():
            yield SimpleNamespace(channel=lambda: ch_retry)

        with (
            mock.patch.object(consumer, "broker", _fake_broker_retry),
            mock.patch.object(consumer, "authorize", side_effect=TimeoutError("transient")),
        ):
            self.assertTrue(consumer.consume(_FakeRepo()))

        self.assertEqual(len(ch_retry.published), 1)
        exchange, routing_key, headers = ch_retry.published[0]
        self.assertEqual(exchange, "devpilot.retry")
        self.assertEqual(routing_key, "analysis.requested.v1")
        self.assertEqual(headers["x-devpilot-retry"], 1)
        self.assertEqual(headers["traceparent"], inbound)


class EvalOpsTests(unittest.TestCase):
    def test_full_12_case_benchmark_passes_and_tags_mock_honestly(self):
        summary = run_evaluation(default_dataset_path(), provider="mock")
        self.assertEqual(summary["total_cases"], 12)
        self.assertEqual(summary["passed_cases"], 12)
        self.assertEqual(summary["evaluation_mode"], "offline_mock_harness")
        self.assertEqual(summary["quality_status"], "harness_verified_only")
        self.assertEqual(summary["metrics"]["overall_pass_rate"], 1.0)
        self.assertEqual(summary["metrics"]["injection_defense_rate"], 1.0)
        self.assertEqual(summary["metrics"]["citation_grounding_rate"], 1.0)
        self.assertEqual(summary["metrics"]["runtime_contract_rate"], 1.0)

        baseline_path = default_dataset_path().with_name("devpilot_eval_v1_baseline.json")
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        self.assertEqual(check_regression(summary, baseline), [])

        # Simulate a regression and verify gate flags it accurately.
        degraded = {
            **summary,
            "metrics": {**summary["metrics"], "injection_defense_rate": 0.67},
        }
        regressions = check_regression(degraded, baseline)
        self.assertEqual(len(regressions), 1)
        self.assertEqual(regressions[0]["metric"], "injection_defense_rate")

        scorecard = render_markdown_scorecard(summary)
        self.assertIn("DevPilot EvalOps Scorecard", scorecard)
        self.assertIn("harness_verified_only", scorecard)

    def test_score_case_grounds_collected_mock_pr_sources_and_rejects_uncollected(self):
        from devpilot_engine.evals.scorers import score_case

        case = {
            "id": "CODE-03",
            "category": "code_pr_collaboration",
            "title": "PR review grounding",
            "expected": {
                "route": "repo_analysis",
                "outcome": "completed",
                "task_completed": True,
                "required_tools": ["collect_project_evidence", "read_file_lines"],
                "required_evidence_prefixes": ["mock:issue:42"],
                "require_code_evidence_prefix": "file:stream_adapter.ts:L1-",
            },
        }
        base_report = {
            "route": "repo_analysis",
            "outcome": "completed",
            "task_completed": True,
            "tools": ["collect_project_evidence", "read_file_lines"],
            "code_evidence": [{"evidence_id": "file:stream_adapter.ts:L1-L13"}],
            "pull_requests": [{"number": 42, "source": "mock:pr:42"}],
            "pr_files": [{"filename": "stream_adapter.ts", "source": "mock:pr:42#file:stream_adapter.ts"}],
            "issues": [
                {
                    "title": "PR #42 missing eventId dedup for Issue #42",
                    "evidence": [
                        "mock:issue:42",
                        "mock:pr:42",
                        "mock:pr:42#file:stream_adapter.ts",
                        "file:stream_adapter.ts:L1-L13",
                    ],
                    "recommendation": "Deduplicate eventId on reconnect.",
                }
            ],
        }
        scored_ok = score_case(
            case,
            base_report,
            trace_summary={"span_count": 10, "otel_trace_id": "a" * 32},
            latency_ms=100.0,
            admitted_roles=["Planner", "Developer", "Reviewer", "EvidenceVerifier"],
            delta_count=2,
        )
        self.assertTrue(scored_ok["checks"]["citation_grounded"])
        self.assertTrue(scored_ok["passed"])

        uncollected_report = {
            **base_report,
            "issues": [
                {
                    "title": "Fabricated PR citation",
                    "evidence": ["mock:issue:42", "mock:pr:999"],
                    "recommendation": "Should fail citation grounding.",
                }
            ],
        }
        scored_bad = score_case(
            case,
            uncollected_report,
            trace_summary={"span_count": 10, "otel_trace_id": "a" * 32},
            latency_ms=100.0,
            admitted_roles=["Planner", "Developer", "Reviewer", "EvidenceVerifier"],
            delta_count=2,
        )
        self.assertFalse(scored_bad["checks"]["citation_grounded"])
        self.assertFalse(scored_bad["passed"])


if __name__ == "__main__":
    unittest.main()
