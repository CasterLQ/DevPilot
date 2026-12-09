"""Unit tests for Phase 4: OpenInference OTLP/JSONL tracing and EvalOps regression harness."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import httpx

from devpilot_engine.analysis.tracing import (
    ExecutionTracer,
    OtlpHttpJsonSpanExporter,
    build_otlp_payload,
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


if __name__ == "__main__":
    unittest.main()
