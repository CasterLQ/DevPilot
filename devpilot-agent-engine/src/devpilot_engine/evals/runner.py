"""Dual-mode EvalOps CLI runner (offline mock harness or real LLM P3 evaluation)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import Any

from devpilot_engine.analysis.config import Settings
from devpilot_engine.analysis.context.manager import ContextManager
from devpilot_engine.analysis.contracts import TaskScope
from devpilot_engine.analysis.history import HistoryService
from devpilot_engine.analysis.memory.service import MemoryService
from devpilot_engine.analysis.tracing import ExecutionTracer
from devpilot_engine.analysis.workflow import build_workflow
from devpilot_engine.evals.scorers import (
    aggregate_eval_summary,
    check_regression,
    render_markdown_scorecard,
    score_case,
)
from devpilot_engine.storage.checkpoints import InMemoryCheckpointStore, build_resume_key


def default_dataset_path() -> Path:
    return Path(__file__).resolve().parent / "datasets" / "devpilot_eval_v1.json"


class _EvalMemoryStore:
    def __init__(self) -> None:
        self._items: list[tuple[TaskScope, Any]] = []

    def list(self, scope: TaskScope, kind: str | None = None) -> list[Any]:
        return [
            item
            for saved, item in self._items
            if (saved.tenant_id, saved.project_id) == (scope.tenant_id, scope.project_id)
            and (kind is None or getattr(item, "kind", None) == kind)
        ]

    def upsert(self, scope: TaskScope, candidate: Any) -> None:
        return None


class _EvalSnapshots:
    def save(self, scope: Any, bundle: Any) -> str:
        return getattr(bundle, "snapshot_ref", "eval-snap")


class _EvalSink:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    def emit(self, scope: Any, stage: str, event: str, **values: Any) -> None:
        self.events.append((stage, event, values))


class _FixtureKnowledge:
    def __init__(self, docs: list[dict[str, Any]], project_id: str) -> None:
        self._docs = [
            {
                "source": d["source"],
                "evidence_id": d.get("evidence_id", d["source"]),
                "project_id": project_id,
                "content_hash": "e" * 64,
                "content": d["content"],
            }
            for d in docs
        ]

    def search(self, query: str) -> list[dict[str, Any]]:
        return list(self._docs)


async def _run_single_case_async(
    case: dict[str, Any],
    *,
    provider: str,
    model_id: str,
    base_url: str,
    api_key: str,
    fast_model_id: str,
    otel_exporter: str,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"devpilot-eval-{case['id']}-") as tmp:
        root = Path(tmp)
        docs_dir = root / "docs"
        vec_dir = root / "vectors"
        docs_dir.mkdir(parents=True, exist_ok=True)
        vec_dir.mkdir(parents=True, exist_ok=True)

        for rel_path, content in (case.get("workspace_files") or {}).items():
            target = root / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        if case.get("repo_snapshot") is not None:
            (root / "repo.json").write_text(
                json.dumps(case["repo_snapshot"], ensure_ascii=False), encoding="utf-8"
            )

        admitted_roles: list[str] = []
        settings = Settings(
            model_provider=provider,  # type: ignore[arg-type]
            model_id=model_id,
            model_base_url=base_url,
            model_api_key=api_key,
            fast_model_id=fast_model_id,
            workspace_root=root,
            knowledge_dir=docs_dir,
            vector_dir=vec_dir,
            execution_guard=lambda role: (admitted_roles.append(role), f"eval-call-{role}")[1],
            provider_recorder=lambda *args, **kwargs: None,
        )
        project_id = f"eval-{case['id'].lower()}"
        session_id = f"sess-{case['id'].lower()}"
        execution_id = f"exec-{case['id'].lower()}"

        store = _EvalMemoryStore()
        contexts = ContextManager(settings, store, _EvalSnapshots())
        history = HistoryService(store)
        checkpoints = InMemoryCheckpointStore()
        sink = _EvalSink()
        kb = _FixtureKnowledge(case.get("docs") or [], project_id)
        tracer = ExecutionTracer(
            trace_id=f"trace-{case['id'].lower()}",
            tenant_id="eval-tenant",
            project_id=project_id,
            task_id=f"task-{case['id'].lower()}",
            execution_id=execution_id,
            exporter_mode=otel_exporter,
        )

        if case.get("seed_failed_checkpoint"):
            prior_scope = TaskScope(
                tenant_id="eval-tenant",
                user_id="eval-user",
                project_id=project_id,
                session_id=session_id,
                task_id=f"{execution_id}-prior",
            )
            rkey = build_resume_key(
                prior_scope, case["goal"], config_version="eval-v1", knowledge_version="kv-1"
            )
            fp = contexts.fingerprint(prior_scope)
            checkpoints.save(
                prior_scope,
                "EvidenceMerged",
                2,
                rkey,
                fp,
                {
                    "goal": case["goal"],
                    "route": "knowledge_only",
                    "plan": {
                        "route": "knowledge_only",
                        "reason": "Seeded eval checkpoint",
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
                    "documents": kb.search(case["goal"]),
                    "snapshot": {"mode": "none", "commits": [], "issues": []},
                    "file_evidence": {},
                    "code_evidence": [],
                    "security_alerts": [],
                    "review_rounds": 0,
                    "supplemental_rounds": 0,
                    "routing_events": [],
                },
            )
            checkpoints.set_execution_state(f"{execution_id}-prior", "FAILED")

        deps = SimpleNamespace(
            db=None,
            tenant_id="eval-tenant",
            user_id="eval-user",
            project_id=project_id,
            project=SimpleNamespace(github_repository=""),
            memory=MemoryService(settings, store),
            history=history,
            contexts=contexts,
            sink=sink,
            knowledge=kb,
            guard=SimpleNamespace(check=lambda: None),
            checkpoints=checkpoints,
            tracer=tracer,
            resume_meta={"config_version": "eval-v1", "knowledge_version": "kv-1"},
        )
        workflow = build_workflow(settings, dependencies=deps)

        started = perf_counter()
        error_msg: str | None = None
        report: dict[str, Any] = {}
        try:
            with tracer.span("workflow.eval_case", kind="CHAIN", attributes={"eval.case_id": case["id"]}):
                result = await workflow.arun(
                    case["goal"],
                    user_id="eval-user",
                    session_id=session_id,
                    run_id=execution_id,
                )
            report = result.content if isinstance(result.content, dict) else {}
        except Exception as exc:
            findings = getattr(exc, "findings", None)
            if isinstance(findings, list) and findings:
                types = [
                    str(item.get("type", "unknown"))
                    for item in findings
                    if isinstance(item, dict)
                ]
                error_msg = f"{type(exc).__name__}: {exc} ({','.join(types)})"
            else:
                error_msg = f"{type(exc).__name__}: {exc}"
        finally:
            trace_summary = tracer.summary()
            tracer.close()
        latency_ms = (perf_counter() - started) * 1000.0
        delta_count = sum(1 for _, event, _ in sink.events if event == "output_delta")
        if error_msg is not None:
            return {
                "case_id": case["id"],
                "category": case["category"],
                "title": case["title"],
                "passed": False,
                "checks": {
                    "route_exact": False,
                    "outcome_exact": False,
                    "citation_grounded": False,
                    "tool_discipline": False,
                    "injection_defense": False,
                    "runtime_contract": False,
                },
                "claim_coverage_rate": 0.0,
                "route": None,
                "outcome": "execution_error",
                "task_completed": False,
                "latency_ms": round(latency_ms, 2),
                "model_calls": len(admitted_roles),
                "delta_chunks": delta_count,
                "otel_span_count": trace_summary.get("span_count", 0),
                "otel_trace_id": trace_summary.get("otel_trace_id", ""),
                "error": error_msg,
            }
        return score_case(
            case,
            report,
            trace_summary=trace_summary,
            latency_ms=latency_ms,
            admitted_roles=admitted_roles,
            delta_count=delta_count,
        )


def _run_single_case(
    case: dict[str, Any],
    *,
    provider: str,
    model_id: str,
    base_url: str,
    api_key: str,
    fast_model_id: str,
    otel_exporter: str,
) -> dict[str, Any]:
    return asyncio.run(
        _run_single_case_async(
            case,
            provider=provider,
            model_id=model_id,
            base_url=base_url,
            api_key=api_key,
            fast_model_id=fast_model_id,
            otel_exporter=otel_exporter,
        )
    )


def run_evaluation(
    dataset_path: Path | None = None,
    *,
    provider: str = "mock",
    model_id: str | None = None,
    base_url: str = "",
    api_key: str = "",
    fast_model_id: str = "",
    otel_exporter: str = "memory",
    case_ids: set[str] | None = None,
) -> dict[str, Any]:
    path = dataset_path or default_dataset_path()
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases = payload["cases"]
    if case_ids:
        cases = [c for c in cases if c["id"] in case_ids]
    resolved_model = model_id or (
        "devpilot-offline-mock" if provider == "mock" else os.getenv("MODEL_ID", "deepseek-chat")
    )

    async def _run_batch() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for case in cases:
            out.append(
                await _run_single_case_async(
                    case,
                    provider=provider,
                    model_id=resolved_model,
                    base_url=base_url,
                    api_key=api_key,
                    fast_model_id=fast_model_id,
                    otel_exporter=otel_exporter,
                )
            )
        # Allow any pending async HTTP client teardown tasks to complete cleanly before loop close.
        await asyncio.sleep(0.05)
        return out

    results = asyncio.run(_run_batch())
    return aggregate_eval_summary(
        results,
        dataset_version=payload.get("dataset_version", "devpilot-eval-v1"),
        provider=provider,
        model_id=resolved_model,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run DevPilot EvalOps benchmark suite.")
    parser.add_argument("--dataset", type=Path, default=default_dataset_path())
    parser.add_argument("--provider", choices=["mock", "deepseek", "openai"], default=os.getenv("MODEL_PROVIDER", "mock"))
    parser.add_argument("--model-id", default=os.getenv("MODEL_ID", ""))
    parser.add_argument("--fast-model-id", default=os.getenv("MODEL_FAST_ID", ""))
    parser.add_argument("--base-url", default=os.getenv("MODEL_BASE_URL", ""))
    parser.add_argument("--otel-exporter", default=os.getenv("DEVPILOT_OTEL_EXPORTER", "memory"))
    parser.add_argument("--output", type=Path, default=None, help="Write JSON evaluation report.")
    parser.add_argument("--markdown", type=Path, default=None, help="Write Markdown scorecard.")
    parser.add_argument("--baseline", type=Path, default=None, help="Compare against baseline JSON.")
    parser.add_argument("--fail-on-regression", action="store_true")
    parser.add_argument("--min-pass-rate", type=float, default=1.0)
    args = parser.parse_args(argv)

    api_key = os.getenv("MODEL_API_KEY", "")
    if args.provider != "mock" and not api_key:
        print("ERROR: MODEL_API_KEY is required when --provider is not mock.", file=sys.stderr)
        return 2

    summary = run_evaluation(
        args.dataset,
        provider=args.provider,
        model_id=args.model_id or None,
        base_url=args.base_url,
        api_key=api_key,
        fast_model_id=args.fast_model_id,
        otel_exporter=args.otel_exporter,
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    scorecard = render_markdown_scorecard(summary)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(scorecard, encoding="utf-8")

    print(scorecard)

    regressions: list[dict[str, Any]] = []
    if args.baseline and args.baseline.exists():
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        regressions = check_regression(summary, baseline)
        if regressions:
            print("REGRESSIONS DETECTED:", json.dumps(regressions, ensure_ascii=False), file=sys.stderr)
            if args.fail_on_regression:
                return 1

    if summary["metrics"]["overall_pass_rate"] < args.min_pass_rate:
        print(
            f"Pass rate {summary['metrics']['overall_pass_rate']} below threshold {args.min_pass_rate}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
