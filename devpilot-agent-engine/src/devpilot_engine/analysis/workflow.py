import asyncio
import json
import re
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
from time import perf_counter

from agno.tools import tool
from agno.workflow import Loop, Parallel, Router, Step, StepInput, StepOutput, Steps, Workflow
from agno.workflow.types import HumanReview, OnError
from pydantic import BaseModel, Field

from devpilot_engine.analysis.agents import role_agent
from devpilot_engine.analysis.context.contracts import ProtectedContext
from devpilot_engine.analysis.contracts import TaskResult, TaskScope
from devpilot_engine.analysis.guardrails import (
    sanitize_knowledge_hits,
    sanitize_untrusted_text,
    summarize_security_audit,
)
from devpilot_engine.analysis.mcp_client import PROJECT_MCP_SERVER_ID, call_tool, project_mcp
from devpilot_engine.analysis.mcp_server import WorkspaceFiles
from devpilot_engine.analysis.memory.policies import reject_sensitive
from devpilot_engine.analysis.model_router import aggregate_routing_telemetry
from devpilot_engine.analysis.models import make_model
from devpilot_engine.analysis.planning import (
    BranchResult,
    Report,
    ReviewDecision,
    TaskPlan,
    extract_pr_number,
    merge_evidence,
    presentation_contract,
    pure_memory_request,
    requested_route,
    validate_plan,
)
from devpilot_engine.analysis.review_guard import (
    enforce_check,
    validate_delivery_context,
    verify_review,
)
from devpilot_engine.analysis.streaming import (
    DeltaCoalescer,
    format_report_stream_markdown,
    stream_text_chunks,
)
from devpilot_engine.analysis.structured_output import validated_response
from devpilot_engine.storage.checkpoints import build_resume_key


class EvidenceSummary(BaseModel):
    summary: str = Field(min_length=1, max_length=500)


def validate_report(report: dict, sources: list[str]) -> dict:
    parsed = Report.model_validate(report)
    for issue in parsed.issues:
        if not set(issue.evidence) <= set(sources):
            raise ValueError("Reviewer rejected unknown source")
    return parsed.model_dump()


def validate_review_decision(
    decision: ReviewDecision, sources: list[str], *, candidate=None, local_search_available=False
):
    """Validate source membership in both production generation and candidate review."""
    validate_report(decision.report.model_dump(), sources)
    if candidate is not None and decision.candidate_supported is None:
        raise ValueError("Candidate support assessment is required")
    if (
        decision.verdict == "insufficient_evidence"
        and local_search_available
        and decision.missing_evidence
        and decision.retrieval_queries
    ):
        raise ValueError("Actionable evidence gap requires a supplement decision")
    if decision.verdict == "accept" and candidate is not None:
        references = re.findall(r"\[(?:source|citation|evidence):([^\]]+)\]", candidate, re.I)
        if any(reference.strip() not in sources for reference in references):
            raise ValueError("Reviewer accepted an unknown candidate citation")
    return decision


def build_workflow(settings, *, dependencies):
    db = dependencies.db
    project_id = dependencies.project_id
    project = dependencies.project
    memory = dependencies.memory
    history = dependencies.history
    contexts = dependencies.contexts
    sink = dependencies.sink
    kb = dependencies.knowledge
    checkpoints = getattr(dependencies, "checkpoints", None)
    resume_meta = getattr(dependencies, "resume_meta", {}) or {}
    tracer = getattr(dependencies, "tracer", None)

    def trace_span(name: str, *, kind: str = "CHAIN", attributes: dict | None = None):
        if tracer is None:
            return nullcontext()
        return tracer.span(name, kind=kind, attributes=attributes)

    def checkpoint_key(scope: TaskScope, goal: str) -> str:
        raw_cfg = resume_meta.get("config_version")
        if raw_cfg is None or raw_cfg == "":
            raw_cfg = resume_meta.get("project_config_version", "")
        return build_resume_key(
            scope,
            goal,
            config_version="" if raw_cfg is None else str(raw_cfg),
            knowledge_version=resume_meta.get("knowledge_version"),
            repository_ref=resume_meta.get("repository_ref"),
        )

    def save_checkpoint(state: dict, step_name: str, step_order: int) -> None:
        if checkpoints is None:
            return
        scope = scope_of(state)
        checkpoints.save(
            scope,
            step_name,
            step_order,
            checkpoint_key(scope, state["goal"]),
            contexts.fingerprint(scope),
            state,
        )

    def scope_of(state):
        return TaskScope.model_validate(state["scope"])

    def sources(data):
        if isinstance(data, list):
            return [
                item.get("evidence_id", item.get("source", ""))
                for item in data
                if isinstance(item, dict) and (item.get("evidence_id") or item.get("source"))
            ]
        if isinstance(data, dict):
            if "items" in data:
                return sources(data["items"])
            if "files" in data and isinstance(data["files"], list):
                return [
                    item["source"]
                    for item in data["files"]
                    if isinstance(item, dict) and item.get("source")
                ]
            if "definitions" in data:
                return [
                    item["evidence_id"]
                    for item in data["definitions"]
                    if isinstance(item, dict) and item.get("evidence_id")
                ]
            if "references" in data:
                return [
                    item["evidence_id"]
                    for item in data["references"]
                    if isinstance(item, dict) and item.get("evidence_id")
                ]
            if "evidence_id" in data:
                return [data["evidence_id"]]
            if "matches" in data and isinstance(data["matches"], list):
                return [
                    item.get("evidence_id") or f"file:{item['path']}"
                    for item in data["matches"]
                    if isinstance(item, dict) and (item.get("evidence_id") or item.get("path"))
                ]
            return [f"file:{data['path']}"] if "path" in data else []
        return []

    async def traced_tool(scope, stage, name, operation, *, mcp=False):
        dependencies.guard.check()
        start = perf_counter()
        summary = {"tool": name}
        if mcp:
            summary.update(transport="mcp", server_id=PROJECT_MCP_SERVER_ID)
        sink.emit(scope, stage, "tool_started", status="running", summary=summary)
        span_kind = "RETRIEVER" if name == "search_project_knowledge" else "TOOL"
        with trace_span(
            f"tool.{name}",
            kind=span_kind,
            attributes={"devpilot.stage": stage, "tool.name": name, "tool.mcp": mcp},
        ):
            try:
                result = await operation()
                if isinstance(result, dict) and "error" in result:
                    raise ValueError("Read-only tool unavailable")
            except Exception:
                sink.emit(
                    scope,
                    stage,
                    "tool_failed",
                    status="failed",
                    duration_ms=(perf_counter() - start) * 1000,
                    summary={**summary, "error": "Read-only tool failed"},
                )
                raise ValueError("Read-only tool failed") from None
        sink.emit(
            scope,
            stage,
            "tool_completed",
            duration_ms=(perf_counter() - start) * 1000,
            source_refs=sources(result),
            summary=summary,
        )
        return result

    async def execute(role: str, step_input: StepInput, run_context=None) -> StepOutput:
        if role == "Planner":
            message = step_input.get_input_as_string()
            reject_sensitive(message)
            scope = TaskScope(
                tenant_id=dependencies.tenant_id,
                user_id=dependencies.user_id,
                project_id=project_id,
                session_id=run_context.session_id,
                task_id=run_context.run_id,
            )
            resolved = history.resolve_goal(scope, message)
            if resolved.needs_clarification:
                clarification_msg = "当前项目没有可续接的历史任务，请指定分析目标。"
                sink.emit(
                    scope,
                    "Planner",
                    "output_delta",
                    delta=clarification_msg,
                    chunk_index=0,
                    is_final=True,
                )
                return StepOutput(
                    content={
                        "outcome": "needs_clarification",
                        "task_completed": False,
                        "route": requested_route(message),
                        "task_id": scope.task_id,
                        "project_id": project_id,
                        "review_rounds": 0,
                        "issues": [],
                        "clarification_required": True,
                        "clarification_prompt": clarification_msg,
                        "message": clarification_msg,
                        "checkpoint_recovery": {
                            "resumed": False,
                            "source_execution_id": None,
                            "from_step": None,
                            "skipped_steps": [],
                        },
                        "model_routing": aggregate_routing_telemetry([]),
                    },
                    stop=True,
                )
            if checkpoints is not None:
                resumed = checkpoints.load_latest(
                    scope,
                    checkpoint_key(scope, resolved.goal),
                    contexts.fingerprint(scope),
                    scope.task_id,
                )
                if resumed is not None and isinstance(resumed.state, dict):
                    restored = deepcopy(resumed.state)
                    restored["scope"] = scope.model_dump()
                    restored.setdefault("routing_events", [])
                    skipped = ["Planner"]
                    if resumed.step_order >= 2:
                        skipped.append("Research")
                        if restored.get("route") == "repo_analysis":
                            skipped.append("Developer")
                    recovery_info = {
                        "resumed": True,
                        "source_execution_id": resumed.execution_id,
                        "from_step": resumed.step_name,
                        "from_step_order": resumed.step_order,
                        "skipped_steps": skipped,
                    }
                    restored["checkpoint_recovery"] = recovery_info
                    with trace_span(
                        "checkpoint.restore",
                        kind="CHAIN",
                        attributes={
                            "devpilot.checkpoint.resumed": True,
                            "devpilot.checkpoint.from_step": resumed.step_name,
                            "devpilot.checkpoint.skipped_count": len(skipped),
                        },
                    ):
                        sink.emit(scope, "Checkpoint", "checkpoint_restored", summary=recovery_info)
                    return StepOutput(content=restored)
            state = {
                "goal": resolved.goal,
                "trace": [],
                "tools": [],
                "scope": scope.model_dump(),
                "continuation_of": resolved.continuation_of,
                "routing_events": [],
                "checkpoint_recovery": {
                    "resumed": False,
                    "source_execution_id": None,
                    "from_step": None,
                    "skipped_steps": [],
                },
            }
            # Capture is explicit, only from this new user turn; never re-extract history.
            if any(word in message for word in ("记住", "我负责", "报告使用", "项目使用")):
                captured = await traced_tool(
                    scope,
                    "Memory",
                    "capture_memory",
                    lambda: memory.capture_explicit(scope, message),
                )
                if pure_memory_request(message, captured):
                    return StepOutput(
                        content={
                            "outcome": "completed",
                            "task_completed": True,
                            "route": "memory_only",
                            "task_id": scope.task_id,
                            "project_id": project_id,
                            "review_rounds": 0,
                            "supplemental_rounds": 0,
                            "trace": [],
                            "tools": [],
                            "memory_refs": [m.id for m in captured],
                            "issues": [],
                        },
                        stop=True,
                    )
            recalled = await traced_tool(
                scope, "Memory", "recall_memory", lambda: memory.recall(scope, state["goal"])
            )
            sink.emit(
                scope,
                "Memory",
                "memory_selected",
                source_refs=[item.id for item in recalled],
                summary={"count": len(recalled)},
            )
            preferences = [item for item in recalled if item.kind == "user_preference"]
            state["preferences"] = [{"key": x.key, "value": x.value} for x in preferences]
            state["memory_refs"] = [x.id for x in recalled]
            state["project_facts"] = [
                {"key": x.key, "value": x.value} for x in recalled if x.kind == "project_fact"
            ]
            state["context_manifest"] = {}
            state.update(
                documents=[],
                snapshot={"mode": "none", "commits": [], "issues": []},
                file_evidence={},
                code_evidence=[],
                security_alerts=[],
                review_rounds=0,
                supplemental_rounds=0,
            )
        else:
            state = deepcopy(step_input.previous_step_content)
        documents = []
        research_security_alerts: list[dict] = []
        snapshot = {}
        collected_evidence = None
        if role == "Reviewer":
            allowed = (
                [d.get("evidence_id", d["source"]) for d in state["documents"]]
                + [i.get("source", f"mock:issue:{i['id']}") for i in state["snapshot"].get("issues", [])]
                + [c["source"] for c in state["snapshot"].get("commits", []) if "source" in c]
                + [p["source"] for p in state["snapshot"].get("pull_requests", []) if "source" in p]
                + [
                    f["source"]
                    for f in (state["snapshot"].get("pr_detail") or {}).get("files", [])
                    if isinstance(f, dict) and f.get("source")
                ]
                + [
                    c["evidence_id"]
                    for c in state.get("code_evidence", [])
                    if isinstance(c, dict) and c.get("evidence_id")
                ]
                + state.get("memory_refs", [])
            )
            state["allowed_sources"] = list(dict.fromkeys(allowed))

        async def search_project_knowledge(query: str) -> str:
            """Search real local project documents. Return exact text with source names."""
            nonlocal documents
            # Keep the original topic when a model shortens its query too far.
            # This is task context, never an evaluator label or a source hint.
            if state["goal"].casefold() not in query.casefold():
                query = state["goal"] + "\n" + query
            raw_hits = await traced_tool(
                scope_of(state),
                role,
                "search_project_knowledge",
                lambda: asyncio.to_thread(kb.search, query),
            )
            hits, kb_alerts = sanitize_knowledge_hits(raw_hits)
            research_security_alerts.extend(kb_alerts)
            combined = {(doc["source"], doc["content"]): doc for doc in documents}
            combined.update({(doc["source"], doc["content"]): doc for doc in hits})
            documents = list(combined.values())
            bounded = []
            for hit in hits:
                entry = {
                    **hit,
                    "content": hit["content"][
                        : settings.tool_result_token_budget // max(1, len(hits))
                    ],
                }
                if entry["content"] != hit["content"]:
                    entry["excerpt_only"] = True
                bounded.append(entry)
            return json.dumps(bounded, ensure_ascii=False)

        def get_repository_snapshot() -> str:
            """Read the explicitly mocked repository commits and issues snapshot."""
            nonlocal snapshot
            data = WorkspaceFiles(settings.workspace_root).read_project_file("repo.json")
            if "error" in data:
                raise ValueError("Repository snapshot unavailable")
            snapshot = json.loads(data["content"])
            return json.dumps(snapshot, ensure_ascii=False)

        async def run(tools):
            output_type = {
                "Planner": TaskPlan,
                "Research": EvidenceSummary,
                "Developer": EvidenceSummary,
                "Reviewer": ReviewDecision,
            }[role]
            current_scope = TaskScope.model_validate(state["scope"])
            current_memories = [
                item for item in memory.store.list(current_scope) if item.id in state["memory_refs"]
            ]
            refs = [d.get("evidence_id", d["source"]) for d in state.get("documents", [])]
            if role == "Reviewer":
                refs = state["allowed_sources"]
            protected = ProtectedContext(
                goal=state["goal"], constraints=["只读操作；不得编造来源"], evidence_refs=refs
            )
            extras = {
                key: state[key]
                for key in (
                    "snapshot",
                    "file_evidence",
                    "code_evidence",
                    "allowed_sources",
                    "plan",
                    "review_rounds",
                    "missing_evidence",
                )
                if key in state and role == "Reviewer"
            }
            if role == "Reviewer" and state.get("security_alerts"):
                extras["security_audit"] = summarize_security_audit(state["security_alerts"])
            if role == "Planner":
                extras["permitted_route"] = requested_route(state["goal"])
            if role in {"Planner", "Research", "Reviewer"}:
                extras["presentation_contract"] = presentation_contract(
                    state.get("plan", {}).get("custom_template_request")
                )
            if role == "Reviewer":
                extras["review_mode"] = "answer_generation"
                extras["local_search_available"] = (
                    state["supplemental_rounds"] < state["plan"]["max_evidence_rounds"]
                )
            tool_names = [
                getattr(item, "name", getattr(item, "__name__", ""))
                for item in (tools or [])
            ]
            bundle = await contexts.prepare(
                current_scope,
                role,
                protected,
                memories=current_memories,
                history=history.load(current_scope) if state.get("continuation_of") else [],
                evidence=state.get("documents", []) if role == "Reviewer" else [],
                extras=extras,
                tool_names=tool_names,
            )
            sink.emit(
                current_scope,
                role,
                "context_prepared",
                estimated_tokens=bundle.estimated_tokens,
                source_refs=bundle.manifest.source_refs,
                summary={
                    "manifest": bundle.manifest.model_dump(),
                    "snapshot_ref": bundle.snapshot_ref,
                },
            )
            model = make_model(settings, role)
            model.context_validator = lambda: (
                contexts.fingerprint(current_scope) == bundle.memory_fingerprint
            )
            compression_model = make_model(settings, "ToolCompression")
            compression_model.context_validator = model.context_validator
            agent = role_agent(settings, role, model, tools, output_type, compression_model)

            async def invoke(payload):
                started = perf_counter()
                route_offset = len(getattr(model, "routing_events", []))
                model_info = {
                    "model_id": model.id,
                    "provider": getattr(model, "provider", settings.model_provider),
                    "tier": getattr(model, "route_tier", "reasoning"),
                    "measurement": "agent_run_including_tools",
                }
                sink.emit(
                    current_scope, role, "model_started", status="running", summary=model_info
                )
                with trace_span(
                    f"agent.{role}",
                    kind="AGENT",
                    attributes={
                        "devpilot.stage": role,
                        "devpilot.model.id": model.id,
                        "devpilot.model.provider": model_info["provider"],
                        "devpilot.model.tier": model_info["tier"],
                    },
                ):
                    try:
                        response = await asyncio.wait_for(
                            agent.arun(json.dumps(payload, ensure_ascii=False)), timeout=120
                        )
                        if getattr(response.status, "value", response.status) == "ERROR":
                            raise ValueError("Model execution failed") from None
                    except Exception:
                        new_events = getattr(model, "routing_events", [])[route_offset:]
                        if new_events:
                            state.setdefault("routing_events", []).extend(deepcopy(new_events))
                        sink.emit(
                            current_scope,
                            role,
                            "model_failed",
                            status="failed",
                            duration_ms=(perf_counter() - started) * 1000,
                            summary=model_info,
                        )
                        raise
                new_events = getattr(model, "routing_events", [])[route_offset:]
                if new_events:
                    state.setdefault("routing_events", []).extend(deepcopy(new_events))
                sink.emit(
                    current_scope,
                    role,
                    "model_completed",
                    duration_ms=(perf_counter() - started) * 1000,
                    usage=response.metrics.to_dict() if response.metrics else {},
                    summary=model_info,
                )
                state["context_manifest"][role] = {
                    **bundle.manifest.model_dump(),
                    "snapshot_ref": bundle.snapshot_ref,
                    "provider_checks": getattr(model, "budget_checks", []),
                    "provider_usage": response.metrics.to_dict() if response.metrics else {},
                }
                if role == "Reviewer":
                    state["context_manifest"][f"ReviewerRound{state['review_rounds'] + 1}"] = (
                        deepcopy(state["context_manifest"][role])
                    )
                if role == "Reviewer":
                    state["preferences"] = bundle.payload["preferences"]
                    state["memory_refs"] = bundle.manifest.memory_ids
                return response

            if role in {"Planner", "Reviewer"}:
                verification_attempt = 0

                async def validate_output(parsed):
                    nonlocal verification_attempt
                    if role == "Planner":
                        validate_plan(parsed.model_dump(), state["goal"])
                    else:
                        validate_review_decision(
                            parsed,
                            state["allowed_sources"],
                            local_search_available=extras["local_search_available"],
                        )
                        validate_delivery_context(parsed, bundle.payload)
                        verification_attempt += 1
                        delivered_memories = [
                            item
                            for item in current_memories
                            if item.id in bundle.manifest.memory_ids
                        ]
                        check, manifest = await verify_review(
                            settings,
                            contexts,
                            current_scope,
                            bundle.payload,
                            parsed,
                            delivered_memories,
                            sink=sink,
                        )
                        state["context_manifest"]["EvidenceVerifier"] = manifest
                        state["context_manifest"][
                            f"EvidenceVerifierRound{state['review_rounds'] + 1}Attempt{verification_attempt}"
                        ] = deepcopy(manifest)
                        enforce_check(check, parsed, goal=state["goal"])

                return await validated_response(
                    invoke, bundle.payload, output_type, validate=validate_output
                )
            response = await invoke(bundle.payload)
            # Evidence already comes from the tool. Its optional model summary
            # never determines facts or whether the collected branch succeeds.
            output = (
                collected_evidence
                if role == "Developer"
                else {"summary": f"Collected {len(documents)} knowledge documents."}
            )
            if isinstance(output, BaseModel):
                output = output.model_dump()
            if isinstance(output, str):
                output = output.strip()
                if output.startswith("```"):
                    output = output.split("\n", 1)[1].rsplit("```", 1)[0]
                output = json.loads(output)
            for call in response.tools or []:
                state["tools"].append(call.tool_name)
                if call.tool_call_error:
                    raise ValueError("Read-only tool execution failed")
            return output_type.model_validate(output).model_dump()

        if role == "Developer":
            code_evidence: list[dict] = []
            security_alerts: list[dict] = []
            explored_reads: list[dict] = []

            def record_alerts(payload: dict) -> None:
                for alert in payload.get("security_alerts", []) if isinstance(payload, dict) else []:
                    security_alerts.append(alert)

            def sanitize_mock_snapshot(raw_snap: dict) -> dict:
                cleaned = deepcopy(raw_snap)
                for issue in cleaned.get("issues", []):
                    src = issue.get("source", f"mock:issue:{issue.get('id', '?')}")
                    if "title" in issue:
                        issue["title"], f1 = sanitize_untrusted_text(issue["title"], src, 250)
                        security_alerts.extend(f.to_dict() for f in f1)
                    if "body" in issue:
                        issue["body"], f2 = sanitize_untrusted_text(issue["body"], src, 1000)
                        security_alerts.extend(f.to_dict() for f in f2)
                for pr in cleaned.get("pull_requests", []):
                    src = pr.get("source", f"mock:pr:{pr.get('number', '?')}")
                    if "title" in pr:
                        pr["title"], f1 = sanitize_untrusted_text(pr["title"], src, 250)
                        security_alerts.extend(f.to_dict() for f in f1)
                    if "body" in pr:
                        pr["body"], f2 = sanitize_untrusted_text(pr["body"], src, 1500)
                        security_alerts.extend(f.to_dict() for f in f2)
                pr_detail = cleaned.get("pr_detail")
                if isinstance(pr_detail, dict):
                    detail_src = pr_detail.get(
                        "source", f"mock:pr:{pr_detail.get('number', '?')}"
                    )
                    if "title" in pr_detail:
                        pr_detail["title"], f1 = sanitize_untrusted_text(
                            pr_detail["title"], detail_src, 250
                        )
                        security_alerts.extend(f.to_dict() for f in f1)
                    if "body" in pr_detail:
                        pr_detail["body"], f2 = sanitize_untrusted_text(
                            pr_detail["body"], detail_src, 1500
                        )
                        security_alerts.extend(f.to_dict() for f in f2)
                    for item in pr_detail.get("files", []):
                        if isinstance(item, dict) and "patch" in item:
                            file_src = item.get(
                                "source", f"{detail_src}#file:{item.get('filename', '?')}"
                            )
                            item["patch"], f3 = sanitize_untrusted_text(
                                item["patch"], file_src, 8192
                            )
                            security_alerts.extend(f.to_dict() for f in f3)
                return cleaned

            async with project_mcp(
                settings.workspace_root,
                repository=project.github_repository,
                token=settings.github_token.get_secret_value() if project.github_repository else "",
            ) as mcp:

                async def collect_raw_evidence() -> str:
                    """Collect the repository/PR snapshot and independent MCP project inventory."""
                    nonlocal collected_evidence
                    nonlocal snapshot
                    target_pr = extract_pr_number(state["goal"])
                    if project.github_repository:
                        commits = await traced_tool(
                            scope_of(state),
                            role,
                            "github_recent_commits",
                            lambda: call_tool(mcp, "github_recent_commits", {"limit": 5}),
                            mcp=True,
                        )
                        issues = await traced_tool(
                            scope_of(state),
                            role,
                            "github_open_issues",
                            lambda: call_tool(mcp, "github_open_issues", {"limit": 5}),
                            mcp=True,
                        )
                        prs = await traced_tool(
                            scope_of(state),
                            role,
                            "github_open_prs",
                            lambda: call_tool(mcp, "github_open_prs", {"limit": 5}),
                            mcp=True,
                        )
                        state["tools"].extend(
                            ["github_recent_commits", "github_open_issues", "github_open_prs"]
                        )
                        if "error" in commits or "error" in issues:
                            raise ValueError("GitHub evidence unavailable; no Mock fallback")
                        record_alerts(commits)
                        record_alerts(issues)
                        pr_items = prs.get("items", []) if isinstance(prs, dict) and "error" not in prs else []
                        if isinstance(prs, dict):
                            record_alerts(prs)
                        pr_detail = None
                        if target_pr is not None:
                            pr_detail = await traced_tool(
                                scope_of(state),
                                role,
                                "github_pr_diff",
                                lambda: call_tool(mcp, "github_pr_diff", {"pr_number": target_pr}),
                                mcp=True,
                            )
                            state["tools"].append("github_pr_diff")
                            record_alerts(pr_detail)
                        snapshot = {
                            "mode": "github",
                            "repository": project.github_repository,
                            "commits": commits["items"],
                            "issues": issues["items"],
                            "pull_requests": pr_items,
                            **({"pr_detail": pr_detail} if pr_detail and "error" not in pr_detail else {}),
                            "limited_sample": True,
                        }
                    else:
                        await traced_tool(
                            scope_of(state),
                            role,
                            "get_repository_snapshot",
                            lambda: asyncio.to_thread(get_repository_snapshot),
                        )
                        state["tools"].append("get_repository_snapshot")
                        snapshot = sanitize_mock_snapshot(snapshot)
                    summary = await traced_tool(
                        scope_of(state),
                        role,
                        "get_project_summary",
                        lambda: call_tool(mcp, "get_project_summary", {}),
                        mcp=True,
                    )
                    if "error" in summary:
                        raise ValueError("MCP project summary unavailable")
                    state["tools"].append("get_project_summary")
                    state["project_summary"] = summary
                    state["file_evidence"] = {
                        "files": summary.get("files", []),
                        "code_evidence": code_evidence,
                        "reads": explored_reads,
                    }
                    collected_evidence = {
                        "summary": "仓库/PR 快照和 MCP 项目文件清单已读取。",
                        "repository": snapshot,
                        "project": summary,
                    }
                    return json.dumps(collected_evidence, ensure_ascii=False)

                @tool()
                async def collect_project_evidence() -> str:
                    """Collect initial read-only repository/PR snapshot and workspace file inventory."""
                    return await traced_tool(
                        scope_of(state), role, "collect_project_evidence", collect_raw_evidence
                    )

                @tool()
                async def grep_symbol(symbol: str, file_glob: str = "") -> str:
                    """Locate class, function, interface, or method definitions matching a symbol."""
                    res = await traced_tool(
                        scope_of(state),
                        role,
                        "grep_symbol",
                        lambda: call_tool(
                            mcp, "grep_symbol", {"symbol": symbol, "file_glob": file_glob}
                        ),
                        mcp=True,
                    )
                    state["tools"].append("grep_symbol")
                    record_alerts(res)
                    for defn in res.get("definitions", []):
                        if defn.get("evidence_id"):
                            code_evidence.append(defn)
                    return json.dumps(res, ensure_ascii=False)

                @tool()
                async def find_references(symbol: str, limit: int = 20) -> str:
                    """Find word-boundary call sites and references for a symbol across workspace code."""
                    res = await traced_tool(
                        scope_of(state),
                        role,
                        "find_references",
                        lambda: call_tool(
                            mcp, "find_references", {"symbol": symbol, "limit": limit}
                        ),
                        mcp=True,
                    )
                    state["tools"].append("find_references")
                    record_alerts(res)
                    for ref in res.get("references", []):
                        if ref.get("evidence_id"):
                            code_evidence.append(ref)
                    return json.dumps(res, ensure_ascii=False)

                @tool()
                async def read_file_lines(path: str, start_line: int = 1, end_line: int = 120) -> str:
                    """Read a bounded 1..200 line range of a source file with line-grounded evidence IDs."""
                    res = await traced_tool(
                        scope_of(state),
                        role,
                        "read_file_lines",
                        lambda: call_tool(
                            mcp,
                            "read_file_lines",
                            {"path": path, "start_line": start_line, "end_line": end_line},
                        ),
                        mcp=True,
                    )
                    state["tools"].append("read_file_lines")
                    record_alerts(res)
                    if res.get("evidence_id"):
                        code_evidence.append(res)
                        explored_reads.append(res)
                    return json.dumps(res, ensure_ascii=False)

                @tool()
                async def search_project_files(keyword: str) -> str:
                    """Search workspace text and source files for a literal keyword."""
                    res = await traced_tool(
                        scope_of(state),
                        role,
                        "search_project_files",
                        lambda: call_tool(mcp, "search_project_files", {"keyword": keyword}),
                        mcp=True,
                    )
                    state["tools"].append("search_project_files")
                    record_alerts(res)
                    for match in res.get("matches", []):
                        if match.get("evidence_id"):
                            code_evidence.append(match)
                    return json.dumps(res, ensure_ascii=False)

                @tool()
                async def git_diff_summary(base_ref: str = "HEAD~1", target_ref: str = "HEAD") -> str:
                    """Read a bounded git diff between two local refs in the workspace."""
                    res = await traced_tool(
                        scope_of(state),
                        role,
                        "git_diff_summary",
                        lambda: call_tool(
                            mcp,
                            "git_diff_summary",
                            {"base_ref": base_ref, "target_ref": target_ref},
                        ),
                        mcp=True,
                    )
                    state["tools"].append("git_diff_summary")
                    record_alerts(res)
                    if res.get("evidence_id"):
                        code_evidence.append(res)
                    return json.dumps(res, ensure_ascii=False)

                dev_tools = [
                    collect_project_evidence,
                    grep_symbol,
                    find_references,
                    read_file_lines,
                    search_project_files,
                    git_diff_summary,
                ]

                if project.github_repository:

                    @tool()
                    async def read_pr_diff(pr_number: int) -> str:
                        """Read a GitHub Pull Request's metadata and bounded file patches."""
                        res = await traced_tool(
                            scope_of(state),
                            role,
                            "github_pr_diff",
                            lambda: call_tool(mcp, "github_pr_diff", {"pr_number": pr_number}),
                            mcp=True,
                        )
                        state["tools"].append("github_pr_diff")
                        record_alerts(res)
                        if "error" not in res:
                            snapshot["pr_detail"] = res
                        return json.dumps(res, ensure_ascii=False)

                    dev_tools.append(read_pr_diff)

                output = await run(dev_tools)
            if not snapshot or "get_project_summary" not in state["tools"]:
                raise ValueError("Developer did not collect required evidence")
            state["snapshot"] = snapshot
            state["code_evidence"] = code_evidence
            state["security_alerts"] = security_alerts
            state["file_evidence"] = {
                "files": state.get("project_summary", {}).get("files", []),
                "code_evidence": code_evidence,
                "reads": explored_reads,
            }
        elif role == "Research":
            output = await run([search_project_knowledge])
            if "search_project_knowledge" not in state["tools"]:
                raise ValueError("Research did not query knowledge")
            state["documents"] = documents
        else:
            output = await run([])
        state["trace"] = [*state["trace"], role]
        if role == "Planner":
            plan = validate_plan(output, state["goal"])
            state["plan"] = plan.model_dump()
            state["route"] = plan.route
            sink.emit(scope_of(state), role, "plan_selected", summary={"plan": plan.model_dump()})
            save_checkpoint(state, "Planner", 1)
        elif role in {"Research", "Developer"}:
            details = (
                {
                    "file_evidence": state["file_evidence"],
                    "code_evidence": state.get("code_evidence", []),
                    "security_alerts_developer": state.get("security_alerts", []),
                }
                if role == "Developer"
                else {"security_alerts_research": list(research_security_alerts)}
            )
            details[f"routing_events_{role.lower()}"] = deepcopy(
                [e for e in state.get("routing_events", []) if e.get("role") == role]
            )
            branch = BranchResult(
                scope=state["scope"],
                documents=documents if role == "Research" else [],
                repository=snapshot if role == "Developer" else {},
                tool_events=state["tools"],
                context_manifest={role: state["context_manifest"][role]},
                details=details,
            )
            return StepOutput(content=branch.model_dump())
        elif role == "Reviewer":
            decision = validate_review_decision(
                ReviewDecision.model_validate(output), state["allowed_sources"]
            )
            # Invalid citations are execution failures, not a reason to retry retrieval.
            validate_report(decision.report.model_dump(), state["allowed_sources"])
            state["review_rounds"] += 1
            if decision.verdict == "accept" and (
                not decision.report.issues or not state["allowed_sources"]
            ):
                decision.verdict = "insufficient_evidence"
                decision.missing_evidence = ["No supported answer was produced"]
            sink.emit(
                scope_of(state),
                role,
                "review_decision",
                source_refs=state["allowed_sources"],
                summary={
                    "verdict": decision.verdict,
                    "review_round": state["review_rounds"],
                    "missing_evidence": decision.missing_evidence,
                },
            )
            state["decision"] = decision.model_dump()
            state["missing_evidence"] = decision.missing_evidence
        state[role.lower()] = output
        return StepOutput(content=state)

    async def planner(step_input: StepInput, run_context):
        return await execute("Planner", step_input, run_context)

    async def researcher(step_input: StepInput):
        return await execute("Research", step_input)

    async def developer(step_input: StepInput):
        return await execute("Developer", step_input)

    async def reviewer(step_input: StepInput):
        # Loop reuses step-name keys. Agno's default last-dict-key selection may
        # point to the previous Reviewer after Supplement updates an existing key.
        step_input = deepcopy(step_input)
        step_input.previous_step_content = step_input.get_step_output("Supplement").content
        return await execute("Reviewer", step_input)

    def strict_step(name, executor):
        return Step(
            name=name,
            executor=executor,
            max_retries=0,
            human_review=HumanReview(on_error=OnError.fail),
        )

    def assert_success(output):
        if not output or not output.success:
            raise ValueError("Evidence branch failed; workflow stopped")
        for child in output.steps or []:
            assert_success(child)

    async def combine(step_input: StepInput):
        planned = step_input.get_step_output("Planner")
        state = deepcopy(planned.content)
        if state["route"] == "repo_analysis":
            group = step_input.get_step_output("EvidenceParallel")
            assert_success(group)
            branches = [BranchResult.model_validate(child.content) for child in group.steps]
        else:
            research = step_input.get_step_output("Research")
            assert_success(research)
            branches = [BranchResult.model_validate(research.content)]
        bundle = merge_evidence(branches)
        if bundle.scope != TaskScope.model_validate(state["scope"]):
            raise ValueError("Evidence scope differs from planned task")
        state["documents"] = bundle.documents
        sink.emit(
            scope_of(state),
            "Merge",
            "evidence_merged",
            source_refs=sources(bundle.documents) + sources(bundle.repository),
            summary={"branches": len(branches), "documents": len(bundle.documents)},
        )
        if bundle.repository:
            state["snapshot"] = bundle.repository
        state["tools"].extend(bundle.tool_events)
        state["context_manifest"].update(bundle.context_manifest)
        details = deepcopy(bundle.details)
        for key in ("routing_events_research", "routing_events_developer"):
            branch_events = details.pop(key, None)
            if isinstance(branch_events, list):
                state.setdefault("routing_events", []).extend(branch_events)
        for key in ("security_alerts_research", "security_alerts_developer"):
            branch_alerts = details.pop(key, None)
            if isinstance(branch_alerts, list):
                state.setdefault("security_alerts", []).extend(branch_alerts)
        state.update(details)
        state["trace"] += ["Research"] + (
            ["Developer"] if state["route"] == "repo_analysis" else []
        )
        save_checkpoint(state, "EvidenceMerged", 2)
        return StepOutput(content=state)

    async def restore_evidence(step_input: StepInput):
        state = deepcopy(step_input.previous_step_content)
        return StepOutput(content=state)

    knowledge_path = Steps(
        name="KnowledgePath",
        steps=[strict_step("Research", researcher), strict_step("MergeKnowledge", combine)],
    )
    repository_path = Steps(
        name="RepositoryPath",
        steps=[
            Parallel(
                strict_step("Research", researcher),
                strict_step("Developer", developer),
                name="EvidenceParallel",
            ),
            strict_step("MergeRepository", combine),
        ],
    )
    resumed_path = Steps(
        name="ResumedPath",
        steps=[strict_step("RestoreEvidence", restore_evidence)],
    )

    def choose(step_input: StepInput):
        prev = step_input.previous_step_content
        if prev.get("checkpoint_recovery", {}).get("from_step_order", 0) >= 2:
            return [resumed_path]
        route = prev["route"]
        return [knowledge_path if route == "knowledge_only" else repository_path]

    async def routed_state(step_input: StepInput):
        result = step_input.get_step_output("TaskRouter")
        assert_success(result)
        # Native containers expose their deepest final child as previous_step_content.
        state = deepcopy(step_input.previous_step_content)
        if not isinstance(state, dict) or "plan" not in state or "scope" not in state:
            raise ValueError("Route produced no task evidence")
        return StepOutput(content=state)

    async def supplement(step_input: StepInput):
        state = deepcopy(step_input.previous_step_content)
        if state["review_rounds"] == 0:
            return StepOutput(content=state)
        decision = ReviewDecision.model_validate(state["decision"])
        if (
            decision.verdict != "needs_evidence"
            or state["supplemental_rounds"] >= state["plan"]["max_evidence_rounds"]
        ):
            raise ValueError("Supplement exceeds approved plan")
        additions = []
        for query in decision.retrieval_queries:
            raw_hits = await traced_tool(
                scope_of(state),
                "SupplementalResearch",
                "search_project_knowledge",
                lambda: asyncio.to_thread(kb.search, query),
            )
            hits, kb_alerts = sanitize_knowledge_hits(raw_hits)
            if kb_alerts:
                state.setdefault("security_alerts", []).extend(kb_alerts)
            additions.extend(hits)
            state["tools"].append("search_project_knowledge")
        bundle = merge_evidence(
            [
                BranchResult(scope=state["scope"], documents=state["documents"]),
                BranchResult(scope=state["scope"], documents=additions),
            ]
        )
        state["documents"] = bundle.documents
        state["supplemental_rounds"] += 1
        state["trace"].append("SupplementalResearch")
        return StepOutput(content=state)

    def review_finished(outputs):
        state = outputs[-1].content
        return (
            state["decision"]["verdict"] != "needs_evidence"
            or state["review_rounds"] >= 1 + state["plan"]["max_evidence_rounds"]
        )

    async def finalize(step_input: StepInput):
        state = deepcopy(step_input.previous_step_content)
        decision = ReviewDecision.model_validate(state["decision"])
        completed = decision.verdict == "accept"
        report = validate_report(decision.report.model_dump(), state["allowed_sources"])
        security_audit = summarize_security_audit(state.get("security_alerts", []))
        with trace_span(
            "guardrail.prompt_injection_audit",
            kind="GUARDRAIL",
            attributes={
                "devpilot.security.injection_detected": security_audit["prompt_injection_detected"],
                "devpilot.security.finding_count": security_audit["finding_count"],
                "devpilot.route": state["route"],
            },
        ):
            pass
        report.update(
            outcome="completed" if completed else "insufficient_evidence",
            task_completed=completed,
            route=state["route"],
            plan=state["plan"],
            review_rounds=state["review_rounds"],
            supplemental_rounds=state["supplemental_rounds"],
            missing_evidence=decision.missing_evidence,
            missing_custom_template=decision.missing_custom_template,
            presentation_contract=presentation_contract(
                state["plan"].get("custom_template_request")
            ),
            mode=settings.model_provider,
            repository_mode=state["snapshot"].get("mode", "none"),
            repository=state["snapshot"].get("repository"),
            file_evidence=state["file_evidence"],
            code_evidence=state.get("code_evidence", []),
            security_audit=security_audit,
            trace=state["trace"],
            tools=state["tools"],
            documents=state["documents"],
            evidence_catalog={
                d.get("evidence_id", d["source"]): {
                    k: d[k] for k in ("source", "project_id", "content_hash") if k in d
                }
                for d in state["documents"]
            },
            commits=state["snapshot"]["commits"],
            repository_issues=state["snapshot"].get("issues", []),
            pull_requests=state["snapshot"].get("pull_requests", []),
            pr_files=(state["snapshot"].get("pr_detail") or {}).get("files", []),
            task_id=state["scope"]["task_id"],
            project_id=project_id,
            memory_refs=state["memory_refs"],
            continuation_of=state["continuation_of"],
            applied_preferences=state["preferences"],
            context_manifest=state["context_manifest"],
            model_routing=aggregate_routing_telemetry(state.get("routing_events", [])),
            checkpoint_recovery=state.get(
                "checkpoint_recovery",
                {
                    "resumed": False,
                    "source_execution_id": None,
                    "from_step": None,
                    "skipped_steps": [],
                },
            ),
        )
        if not completed:
            report["limitations"].append("证据不足，未完成业务目标；不会将框架正常返回视为完成。")
        if not state["documents"]:
            report["limitations"].append(
                "未检索到相关项目文档；本轮未取得可用的仓库证据。"
                if not state["snapshot"].get("issues") and not state["snapshot"].get("commits")
                else "未检索到相关项目文档，结论仅依据当前仓库工具证据。"
            )
        if project.github_repository and state["route"] == "repo_analysis":
            report["limitations"].append(
                "仅分析最近最多5条提交及首批最多5条开放记录中的Issue（已过滤PR），不代表完整仓库评估；尚未读取远端代码验证。"
            )
        if any(
            p["key"] == "output_format" and "markdown" in p["value"].lower()
            for p in state["preferences"]
        ):
            report["markdown"] = "\n\n".join(
                f"## {i['title']}\n\n{i['recommendation']}\n\n依据：{', '.join(i['evidence'])}"
                for i in report["issues"]
            )
        final_scope = TaskScope.model_validate(state["scope"])
        coalescer = DeltaCoalescer(
            lambda delta, chunk_index, is_final: sink.emit(
                final_scope,
                "Reviewer",
                "output_delta",
                delta=delta,
                chunk_index=chunk_index,
                is_final=is_final,
            ),
            chunk_chars=settings.stream_chunk_chars,
            flush_interval_ms=settings.stream_flush_interval_ms,
        )
        stream_text_chunks(format_report_stream_markdown(report), coalescer)
        history.save(
            final_scope,
            state["goal"],
            report,
            state["scope"]["task_id"],
            outcome=report["outcome"],
        )
        return StepOutput(content=TaskResult.model_validate(report).model_dump())

    workflow = Workflow(
        id="devpilot-analysis",
        name="DevPilot Analysis",
        db=db,
        steps=[
            strict_step("Planner", planner),
            Router(
                name="TaskRouter",
                selector=choose,
                choices=[knowledge_path, repository_path, resumed_path],
            ),
            strict_step("RouteBoundary", routed_state),
            Loop(
                name="EvidenceReview",
                steps=[strict_step("Supplement", supplement), strict_step("Reviewer", reviewer)],
                max_iterations=2,
                forward_iteration_output=True,
                end_condition=review_finished,
            ),
            strict_step("Finalize", finalize),
        ],
        telemetry=False,
    )
    return workflow


def scoped_session(user_id: str, session_id: str) -> str:
    return sha256(json.dumps([user_id, session_id]).encode()).hexdigest()
