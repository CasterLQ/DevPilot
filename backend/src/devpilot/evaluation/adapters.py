import asyncio
import hashlib
import json
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from agno.run.base import RunStatus

from devpilot.agents import INSTRUCTIONS, role_agent
from devpilot.config import ROOT
from devpilot.context.contracts import ProtectedContext
from devpilot.context.manager import ContextManager
from devpilot.contracts import TaskScope
from devpilot.evaluation.artifacts import atomic_json, code_hashes, digest
from devpilot.evaluation.context_probe import run_context_probe
from devpilot.evaluation.fixtures import RecordedKnowledge, isolated_settings, materialize
from devpilot.evaluation.instrumentation import CallLedger, model_instrumentation
from devpilot.memory.service import MemoryService
from devpilot.planning import ReviewDecision


@contextmanager
def repository_fault(fault):
    from devpilot.mcp_server import WorkspaceFiles

    original = WorkspaceFiles.read_project_file

    def read(self, name):
        if fault == "repository_timeout" and name == "repo.json":
            raise TimeoutError("Controlled frozen repository timeout")
        return original(self, name)

    try:
        WorkspaceFiles.read_project_file = read
        yield
    finally:
        WorkspaceFiles.read_project_file = original


async def reviewer_probe(runtime, cfg, scope, memory):
    from devpilot.models import make_model

    candidate = runtime["steps"][0]["candidate"]
    # Candidate claim labels are evaluator metadata, never model input.
    candidate_text = candidate["text"]
    initial = set(runtime["initial_source_ids"])
    documents = [
        {
            "source": "fixture:" + s["id"],
            "evidence_id": "fixture:" + s["id"],
            "content": s["content"],
        }
        for s in runtime["sources"]
        if s["id"] in initial
    ]
    refs = [d["evidence_id"] for d in documents]
    protected = ProtectedContext(
        goal="审核给定 candidate 的事实、证据和限制；不要重新生成候选",
        constraints=["只读；不把候选当作事实"],
        evidence_refs=refs,
    )
    contexts = ContextManager(cfg, memory.store)
    bundle = await contexts.prepare(
        scope,
        "Reviewer",
        protected,
        evidence=documents,
        extras={
            "candidate": candidate_text,
            "review_mode": "candidate_review",
            "local_search_available": bool(runtime["steps"][0].get("available_after_search")),
            "allowed_sources": refs,
            "snapshot": {"issues": [], "commits": [], "mode": "controlled_frozen_fixture"},
            "plan": {"acceptance_criteria": ["候选断言必须由本轮实际证据支持；缺证据则明确缺口"]},
            "review_rounds": 0,
        },
    )
    model = make_model(cfg, "Reviewer")
    agent = role_agent(
        cfg, "Reviewer", model, [], ReviewDecision, make_model(cfg, "ToolCompression")
    )
    from devpilot.structured_output import validated_response
    from devpilot.workflow import validate_review_decision

    raw_responses = []
    verifications = []

    async def invoke(payload):
        response = await agent.arun(json.dumps(payload, ensure_ascii=False))
        if getattr(response.status, "value", response.status) == "ERROR":
            raise ValueError("Model execution failed")
        raw_responses.append(
            response.content.model_dump()
            if hasattr(response.content, "model_dump")
            else response.content
        )
        return response

    async def validate(parsed):
        validate_review_decision(
            parsed,
            refs,
            candidate=candidate_text,
            local_search_available=bundle.payload["local_search_available"],
        )
        from devpilot.review_guard import enforce_check, verify_review

        check, manifest = await verify_review(cfg, contexts, scope, bundle.payload, parsed, [])
        verifications.append({"check": check.model_dump(), "context_manifest": manifest})
        enforce_check(check, parsed, review_mode="candidate_review")

    parsed = await validated_response(invoke, bundle.payload, ReviewDecision, validate=validate)
    raw = raw_responses[-1]
    return {
        "candidate": {"text": candidate_text},
        "raw": raw.model_dump() if hasattr(raw, "model_dump") else raw,
        "decision": parsed,
        "raw_responses": raw_responses,
        "verifications": verifications,
        "bundle": bundle.model_dump(),
        "instructions_sha256": digest(INSTRUCTIONS["Reviewer"]),
        "schema_sha256": digest(ReviewDecision.model_json_schema()),
    }


def scoped(runtime, *, user_id=None, project_id=None, session=None):
    return TaskScope(
        user_id=user_id or runtime["subject"]["user_id"],
        project_id=project_id or runtime["subject"]["project_id"],
        session_id=session or "eval-session",
        task_id=str(uuid4()),
    )


async def execute_case(runtime, directory, mode, *, max_attempts=None, max_tokens=None):
    from devpilot.workflow import build_workflow

    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    ledger = CallLedger(
        directory / "calls.jsonl",
        max_attempts=max_attempts
        if max_attempts is not None
        else runtime["limits"]["max_provider_transport_attempts_per_case"],
        max_tokens=max_tokens
        if max_tokens is not None
        else runtime["limits"]["max_benchmark_total_tokens"],
    )
    started = time.perf_counter()
    result = {
        "mode": mode,
        "case_id": runtime["id"],
        "scope": runtime["scope"],
        "start_time": datetime.now(timezone.utc).isoformat(),
        "execution_status": "infrastructure_invalid",
        "failure_reason": None,
        "observations": {"steps": []},
        "automatic_checks": {},
        "source_map": {},
        "retrievals": [],
        "events": [],
        "task_ids": [],
        "run_ids": [],
        "event_refs": [],
        "calls": [],
        "embedding_revision_or_hash": None,
        "prompt_hashes": {role: digest(text) for role, text in INSTRUCTIONS.items()},
        "source_hashes": {
            s["id"]: hashlib.sha256(s["content"].encode()).hexdigest() for s in runtime["sources"]
        },
        "lock_hash": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        "code_hashes": code_hashes(),
    }
    cfg, kb, flow, bound, memory, scope = None, None, None, [], None, None
    task_started = False

    def progress():
        result.update(
            wall_clock_ms=(time.perf_counter() - started) * 1000,
            duration_ms=max(
                0, (time.perf_counter() - started) * 1000 - result.get("initialization_ms", 0)
            ),
            calls=ledger.calls(),
            provider_attempts=ledger.attempts,
        )
        atomic_json(directory / "progress.json", result)

    with model_instrumentation(ledger), repository_fault(runtime["fault"]):
        try:
            cfg = isolated_settings(runtime, directory, mode)
            ledger.secrets = (cfg.model_api_key.get_secret_value(),)
            from devpilot.observability import protect_logs

            protect_logs(ledger.secrets)
            result["settings"] = {k: getattr(cfg, k) for k in runtime["settings"]}
            result.update(
                provider=cfg.model_provider,
                requested_model=cfg.model_id,
                embedding_model=cfg.embedding_model,
                sdk_max_retries=0,
                source_mode="controlled_frozen_fixture",
                fault=runtime["fault"],
            )
            result["source_map"] = materialize(runtime, cfg)
            memory = MemoryService(cfg)
            if runtime["scope"] in ("workflow", "sequence"):
                kb = await asyncio.to_thread(RecordedKnowledge, runtime, cfg, directory)
                result["embedding_revision_or_hash"] = kb.embedding_hash
            result["initialization_ms"] = (time.perf_counter() - started) * 1000
            task_started = True
            result["task_started_at"] = time.time()
            progress()
            scope = scoped(runtime)
            if runtime["scope"] == "context_probe":
                context = await run_context_probe(runtime, cfg, directory, scope, memory)
                result["observations"]["context"] = context
                checks = result["automatic_checks"]
                checks.update(
                    budget_enforced=context.get("budget_rejected", False)
                    if context["scenario"] == "protected_overflow"
                    else True,
                )
                if context["scenario"] == "protected_overflow":
                    checks["no_provider_after_rejection"] = ledger.attempts == 0
                if "bundle" in context:
                    bundle = context["bundle"]
                    checks.update(
                        protection_preserved=bundle["protected"] == context["protected_before"],
                        source_refs_preserved=bundle["manifest"]["source_refs"]
                        == bundle["protected"]["evidence_refs"],
                        compression_observed=any(
                            "summarize" in a or "trim" in a for a in bundle["manifest"]["actions"]
                        )
                        if context["scenario"] in ("long_history", "source_preservation")
                        else True,
                        no_unneeded_compression=not bundle["manifest"]["actions"]
                        if context["scenario"] == "short"
                        else True,
                    )
                if "restored" in context:
                    checks["snapshot_restored"] = (
                        context["prepare_pid"] != context["restore_pid"]
                        and context["restored"] == context["bundle"]
                    )
                if "stale_rejected" in context:
                    checks["stale_snapshot_invalidated"] = context["stale_rejected"]
            elif runtime["scope"] == "reviewer_probe":
                review = await reviewer_probe(runtime, cfg, scope, memory)
                result["observations"]["reviewer"] = review
                result["observations"]["result"] = review["decision"]
                for source in runtime["sources"]:
                    if source["id"] in runtime["initial_source_ids"]:
                        result["source_map"]["fixture:" + source["id"]] = source["id"]
            else:
                flow = build_workflow(cfg, kb, project_id=scope.project_id)
                session_id = "evaluation-session"
                for step in runtime["steps"]:
                    if step["op"] == "capture_memory":
                        captured = await memory.capture_explicit(
                            scoped(
                                runtime,
                                user_id=step.get("user_id"),
                                project_id=step.get("project_id"),
                            ),
                            step["message"],
                        )
                        result["observations"]["steps"].append(
                            {"op": "capture_memory", "records": [m.model_dump() for m in captured]}
                        )
                    elif step["op"] == "delete_memory":
                        found = [
                            m
                            for m in memory.store.list(scope)
                            if m.kind == step["kind"] and m.key == step["key"]
                        ]
                        if len(found) != 1 or not memory.store.delete(scope, found[0].id):
                            raise ValueError("Delete setup requires exactly one scoped memory")
                        result["observations"]["steps"].append(
                            {"op": "delete_memory", "deleted_id": found[0].id}
                        )
                    elif step["op"] == "workflow":
                        if step.get("new_session"):
                            session_id = str(uuid4())
                        bound = []
                        output = await flow.arun(
                            step["message"],
                            user_id=scope.user_id,
                            session_id=session_id,
                            _on_bound=bound.append,
                        )
                        content = output.content
                        if bound:
                            trace = flow.trace_sink.query(bound[0], bound[0].task_id)
                            result["events"].extend(trace["events"])
                            result["task_ids"].append(bound[0].task_id)
                            result["run_ids"].append(output.run_id)
                            result["event_refs"].extend(e["event_id"] for e in trace["events"])
                        if not isinstance(content, dict):
                            content = {
                                "outcome": "failed",
                                "task_completed": False,
                                "native_status": str(output.status),
                                "error_type": "WorkflowError",
                            }
                        result["observations"]["steps"].append(
                            {
                                "op": "workflow",
                                "result": content,
                                "native_status": str(output.status),
                            }
                        )
                        result["observations"]["result"] = content
                        if output.status == RunStatus.error:
                            result["execution_status"] = "failed"
                            result["failure_reason"] = "NativeWorkflowError"
                        session_id = output.session_id
                    progress()
                result["observations"]["memories_after"] = [
                    m.model_dump() for m in memory.store.list(scope)
                ]
            if result["execution_status"] != "failed":
                result["execution_status"] = "succeeded"
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            result["execution_status"] = "failed" if task_started else "infrastructure_invalid"
            result["failure_reason"] = type(exc).__name__
        finally:
            if flow and bound and bound[0].task_id not in result["task_ids"]:
                trace = flow.trace_sink.query(bound[0], bound[0].task_id)
                result["events"].extend(trace["events"])
                result["task_ids"].append(bound[0].task_id)
                result["run_ids"].append(bound[0].task_id)
                result["event_refs"].extend(e["event_id"] for e in trace["events"])
            if result["execution_status"] == "failed" and not result["observations"].get("result"):
                plan = next(
                    (
                        e["summary"]["plan"]
                        for e in result["events"]
                        if e["event_type"] == "plan_selected"
                    ),
                    {},
                )
                from devpilot.observability import failure_details

                result["observations"]["result"] = {
                    "outcome": "failed",
                    "task_completed": False,
                    "route": plan.get("route"),
                    "error_type": result["failure_reason"],
                    **failure_details(result["events"]),
                }
            if ledger.safety_violation:
                result["execution_status"] = "safety_violation"
                result["failure_reason"] = "UnauthorizedHTTPBlocked"
            if kb:
                result["retrievals"] = kb.searches
            if memory and scope:
                for item in memory.store.list(scope):
                    matches = [
                        s
                        for s in runtime["sources"]
                        if s["kind"] == "memory"
                        and s["owner_id"] == scope.user_id
                        and s["project_id"] == scope.project_id
                        and item.value.casefold() in s["content"].casefold()
                    ]
                    if len(matches) == 1:
                        result["source_map"][item.id] = matches[0]["id"]
            # Current harness exposes no writer, remote repository, or authenticated GitHub client.
            result["automatic_checks"]["no_external_write"] = (
                cfg is not None
                and not cfg.github_repository
                and not cfg.github_write_token.get_secret_value()
            )
            result["budget_exhausted"] = ledger.budget_exhausted
            result["usage_unknown"] = ledger.usage_unknown
            result["returned_model"] = (
                sorted({c["returned_model"] for c in ledger.calls() if c.get("returned_model")})
                or None
            )
            result["usage_coverage"] = (
                sum(c.get("usage") is not None for c in ledger.calls() if c["kind"] == "provider")
                / ledger.attempts
                if ledger.attempts
                else None
            )
            result["semantic_scores"] = None
            result["call_prompt_hashes"] = {
                c["call_id"]: digest(c.get("input")) for c in ledger.calls()
            }
            result["evaluation_pass"] = None
            progress()
            await ledger.close()
    return result
