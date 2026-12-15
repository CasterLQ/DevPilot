"""Real Agno workflow adapter with fenced MySQL application boundaries."""

import asyncio
import json
import os
from types import SimpleNamespace

from agno.db.base import SessionType

from devpilot_engine.analysis.config import Settings
from devpilot_engine.analysis.context.manager import ContextManager
from devpilot_engine.analysis.history import HistoryService
from devpilot_engine.analysis.memory.service import MemoryService
from devpilot_engine.analysis.scope import digest
from devpilot_engine.analysis.tracing import ExecutionTracer, current_traceparent
from devpilot_engine.analysis.workflow import build_workflow
from devpilot_engine.runtime.guard import ExecutionGuard
from devpilot_engine.runtime.resources import RuntimeKnowledge, resolve
from devpilot_engine.serialization import encode
from devpilot_engine.storage.analysis import MemoryStore, NativeDatabase, Snapshots
from devpilot_engine.storage.checkpoints import MySqlCheckpointStore
from devpilot_engine.storage.database import database
from devpilot_engine.storage.json_values import equivalent


class EventSink:
    def __init__(self, repository, lease, settings):
        self.repository, self.lease, self.settings = repository, lease, settings

    def emit(self, scope, stage, event, **values):
        if event in ("tool_completed", "tool_failed"):
            # Persist safe terminal metadata for the product MCP history, under the same lease.
            self.repository.record_tool(self.lease, scope, stage, event, values)
        if event == "context_prepared":
            self.repository.emit(
                self.lease,
                "context_prepared",
                {
                    "stage": stage,
                    "estimated_input_tokens": int(values["estimated_tokens"]),
                    "context_budget": self.settings.context_token_budget,
                    "snapshot_ref": values["summary"]["snapshot_ref"],
                    "source_count": len(values.get("source_refs", [])),
                },
            )
        elif event == "tool_completed":
            self.repository.emit(
                self.lease,
                "tool_completed",
                {
                    "stage": stage,
                    "tool_name": values.get("summary", {}).get("tool", "readonly_tool"),
                    "duration_ms": max(0, int(values.get("duration_ms", 0))),
                    "source_refs": [
                        str(value)[:1024] for value in values.get("source_refs", []) if value
                    ][:64],
                },
            )
        elif event == "output_delta":
            delta = str(values.get("delta", ""))
            if delta:
                self.repository.emit(
                    self.lease,
                    "output_delta",
                    {
                        "stage": stage,
                        "delta": delta[:4096],
                        "chunk_index": max(0, int(values.get("chunk_index", 0))),
                        "is_final": bool(values.get("is_final", False)),
                    },
                )
        elif event == "checkpoint_restored":
            from_step = str((values.get("summary") or {}).get("from_step") or "unknown")
            self.repository.emit(
                self.lease,
                "stage_changed",
                {
                    "stage": "Checkpoint",
                    "status": "completed",
                    "summary": f"checkpoint_restored:{from_step}",
                },
            )
        elif event in (
            "model_started",
            "model_completed",
            "model_failed",
            "tool_started",
            "plan_selected",
        ):
            status = (
                "failed"
                if event == "model_failed"
                else "completed"
                if event == "model_completed"
                else "running"
            )
            self.repository.emit(
                self.lease, "stage_changed", {"stage": stage, "status": status, "summary": event}
            )


def build_resume_meta(command: dict, registered: dict | None = None) -> dict:
    payload = command.get("payload") or {}
    config_version = payload.get("project_config_version")
    if config_version is None and registered:
        config_version = registered.get("config_version")
    if config_version is None:
        config_version = payload.get("config_version", "")
    return {
        "config_version": "" if config_version is None else str(config_version),
        "knowledge_version": payload.get("knowledge_version"),
        "repository_ref": payload.get("repository_ref"),
    }


class AnalysisRuntime:
    @staticmethod
    def execute(command, lease, dependencies):
        repository, authorize = dependencies
        provider = os.getenv("MODEL_PROVIDER", "mock")
        guard = ExecutionGuard(
            command,
            lease,
            repository,
            authorize,
            provider=provider,
            max_calls=int(
                os.getenv("DEVPILOT_MODEL_CALL_LIMIT", "64" if provider == "mock" else "8")
            ),
        )
        guard.check()
        registered = resolve(command)
        knowledge = RuntimeKnowledge(registered, command["tenant_id"], command["project_id"])
        guard.knowledge = knowledge
        if registered.get("repository_ref") != command["payload"]["repository_ref"]:
            raise ValueError("REPOSITORY_BINDING_MISMATCH")
        settings = Settings(
            model_provider=provider,
            model_id=os.getenv("MODEL_ID", "deepseek-flash"),
            model_base_url=os.getenv("MODEL_BASE_URL", ""),
            model_api_key=os.getenv("MODEL_API_KEY", ""),
            fast_model_provider=os.getenv("MODEL_FAST_PROVIDER", ""),
            fast_model_id=os.getenv("MODEL_FAST_ID", ""),
            fast_model_base_url=os.getenv("MODEL_FAST_BASE_URL", ""),
            fast_model_api_key=os.getenv("MODEL_FAST_API_KEY", ""),
            fallback_model_provider=os.getenv("MODEL_FALLBACK_PROVIDER", ""),
            fallback_model_id=os.getenv("MODEL_FALLBACK_ID", ""),
            fallback_model_base_url=os.getenv("MODEL_FALLBACK_BASE_URL", ""),
            fallback_model_api_key=os.getenv("MODEL_FALLBACK_API_KEY", ""),
            model_max_retries=int(os.getenv("MODEL_MAX_RETRIES", "2")),
            model_retry_base_seconds=float(os.getenv("MODEL_RETRY_BASE_SECONDS", "0.5")),
            github_token=os.getenv("GITHUB_READ_TOKEN", ""),
            workspace_root=registered["workspace"],
            knowledge_dir=registered["docs"],
            vector_dir=registered["vectors"],
            context_token_budget=command["payload"]["context_budget"],
            model_max_output_tokens=command["payload"]["output_budget"],
            execution_guard=guard.admit,
            provider_recorder=guard.record,
        )
        if provider != "mock" and not settings.model_api_key.get_secret_value():
            raise ValueError("MODEL_CONFIGURATION_REQUIRED")
        native = NativeDatabase()
        tracer = ExecutionTracer(
            trace_id=command["trace_id"],
            tenant_id=command["tenant_id"],
            project_id=command["project_id"],
            task_id=command["task_id"],
            execution_id=command["execution_id"],
            traceparent=current_traceparent(),
        )
        try:
            # Locked SDK initialization remains contained in the database adapter.
            for table in ("sessions", "runs", "memories"):
                if native.db._get_table(table_type=table, create_table_if_not_found=True) is None:
                    raise RuntimeError("Native database initialization failed")
            owner = digest([command["tenant_id"], command["payload"]["requested_by"]])
            session = "dp-" + digest(
                [
                    command["tenant_id"],
                    command["payload"]["requested_by"],
                    command["project_id"],
                    command["payload"]["session_id"],
                ]
            )
            existing = native.db.get_session(session, session_type=SessionType.WORKFLOW)
            if existing is not None and existing.user_id != owner:
                raise ValueError("NATIVE_SESSION_SCOPE_MISMATCH")
            store = MemoryStore(native.db, command["execution_id"], guard)
            history = HistoryService(store)
            snapshots = Snapshots(command["execution_id"], guard)
            contexts = ContextManager(settings, store, snapshots)
            sink = EventSink(repository, lease, settings)
            checkpoints = MySqlCheckpointStore(command["execution_id"], guard)
            wiring = SimpleNamespace(
                db=native.db,
                tenant_id=command["tenant_id"],
                user_id=command["payload"]["requested_by"],
                project_id=command["project_id"],
                project=SimpleNamespace(github_repository=registered.get("github_repository", "")),
                memory=MemoryService(settings, store),
                history=history,
                contexts=contexts,
                sink=sink,
                knowledge=knowledge,
                guard=guard,
                checkpoints=checkpoints,
                tracer=tracer,
                resume_meta=build_resume_meta(command, registered),
            )
            with database() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO m3_native_binding(execution_id,native_session_id,native_user_id,native_run_id) VALUES (%s,%s,%s,%s)",
                    (command["execution_id"], session, owner, command["execution_id"]),
                )
                connection.commit()
            workflow = build_workflow(settings, dependencies=wiring)
            with tracer.span(
                "workflow.devpilot_analysis",
                kind="CHAIN",
                attributes={"devpilot.provider": provider},
            ):
                result = asyncio.run(
                    workflow.arun(
                        command["payload"]["goal"],
                        user_id=owner,
                        session_id=session,
                        run_id=command["execution_id"],
                    )
                )
            report = result.content
            if not isinstance(report, dict) or report.get("outcome") not in {
                "completed",
                "insufficient_evidence",
                "needs_clarification",
            }:
                raise ValueError("INVALID_WORKFLOW_RESULT")
            native.db.upsert_run(result, session_id=session, user_id=owner)
            # Agno owns separate session/run transactions. Verify both before application commit.
            fresh = NativeDatabase()
            try:
                saved = fresh.db.get_session(
                    session, session_type=SessionType.WORKFLOW, user_id=owner
                )
                run = (
                    next(
                        (
                            item
                            for item in (saved.runs or [])
                            if item.run_id == command["execution_id"]
                        ),
                        None,
                    )
                    if saved
                    else None
                )
                with database() as connection, connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT run_data FROM m3_runs WHERE run_id=%s AND session_id=%s AND user_id=%s",
                        (command["execution_id"], session, owner),
                    )
                    raw = cursor.fetchone()
                if (
                    run is None
                    or raw is None
                    or not equivalent(
                        json.loads(raw["run_data"])["content"], json.loads(encode(report))
                    )
                ):
                    raise RuntimeError("NATIVE_RUN_READBACK_FAILED")
            finally:
                fresh.close()
            guard.check()
            with database() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE m3_native_binding SET verified=true WHERE execution_id=%s",
                    (command["execution_id"],),
                )
                cursor.execute(
                    "SELECT COUNT(*) AS calls FROM m3_model_call WHERE execution_id=%s",
                    (command["execution_id"],),
                )
                admitted = cursor.fetchone()["calls"]
                connection.commit()
            report.update(
                executor_mode="agno",
                model_provider=provider,
                execution_id=command["execution_id"],
                native_run_id=command["execution_id"],
                task_id=command["task_id"],
                admitted_model_calls=admitted,
                observability_trace=tracer.summary(),
            )
            return report
        finally:
            tracer.close()
            native.close()
