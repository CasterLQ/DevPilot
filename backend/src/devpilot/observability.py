"""Scoped application events complement native Agno runs; no raw prompts/results copied."""

import json
import logging
import re
import sqlite3
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from pydantic import Field

from devpilot.contracts import TaskScope


def task_lifecycle(status, workflow_id):
    return {
        "PAUSED": "waiting_approval" if workflow_id == "devpilot-publish-issue" else "paused",
        "ERROR": "failed",
    }.get(status, status.lower())


def redact(value, secrets=()):
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]"
            if re.fullmatch(
                r"(?i)(?:api[_ -]?key|authorization|password|token|access_token|密码|密钥)", str(k)
            )
            else redact(v, secrets)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item, secrets) for item in value]
    if not isinstance(value, str):
        return value
    for secret in secrets:
        if secret:
            value = value.replace(secret, "[REDACTED]")
    value = re.sub(
        r"""(?i)((?:api[_ -]?key|authorization|password|token|密码|密钥)["']?\s*(?:[:=：]|是|为)\s*)(?:["'][^"']*["']|Bearer\s+[^\s,;]+|[^\s,;}\]]+)""",
        r"\1[REDACTED]",
        value,
    )
    return re.sub(r"(?i)\bbearer\s+[a-z0-9._-]+|\bsk-[a-z0-9_-]{12,}", "[REDACTED]", value)


class RedactionFilter(logging.Filter):
    def __init__(self):
        super().__init__()
        self.secrets = set()

    def filter(self, record):
        record.msg = redact(record.getMessage(), self.secrets)
        record.args = ()
        if record.exc_info:
            record.exc_text = redact(
                "".join(traceback.format_exception(*record.exc_info)), self.secrets
            )
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact(record.exc_text, self.secrets)
        return True


def protect_logs(secrets=()):
    for name in ("agno", "agno-agent", "agno-team", "agno-workflow", "devpilot"):
        logger = logging.getLogger(name)
        guard = next((f for f in logger.filters if isinstance(f, RedactionFilter)), None)
        if guard is None:
            guard = RedactionFilter()
            logger.addFilter(guard)
        guard.secrets.update(secret for secret in secrets if secret)


def failure_details(events):
    """Safe user-facing explanation from actual trace events, never exception text."""
    allowed_tools = {
        "collect_project_evidence",
        "get_repository_snapshot",
        "github_recent_commits",
        "github_open_issues",
        "get_project_summary",
        "search_project_knowledge",
        "read_project_file",
        "recall_memory",
        "capture_memory",
    }
    for event in reversed(events):
        if (
            event.get("event_type") == "context_invalidated"
            and event.get("stage") == "EvidenceVerifier"
        ):
            return {
                "failure_stage": "EvidenceVerifier",
                "failure_tool": None,
                "reason": "核查期间有效记忆发生变化，任务未完成。",
            }
        name = event.get("summary", {}).get("tool")
        if event.get("event_type") == "tool_failed" and name in allowed_tools:
            repository = name in {
                "collect_project_evidence",
                "get_repository_snapshot",
                "github_recent_commits",
                "github_open_issues",
            }
            return {
                "failure_stage": event.get("stage")
                if event.get("stage") in {"Developer", "Research", "Memory", "Reviewer"}
                else "Workflow",
                "failure_tool": name,
                "reason": "只读仓库证据采集失败，未完成本次分析，也未执行修复或外部写入。"
                if repository
                else "本次任务所需的只读工具执行失败，分析未完成。",
            }
    for event in reversed(events):
        if event.get("event_type") == "model_failed" and event.get("stage") in {
            "Planner",
            "Research",
            "Developer",
            "Reviewer",
            "EvidenceVerifier",
        }:
            return {
                "failure_stage": event["stage"],
                "failure_tool": None,
                "reason": "分析模型在本阶段未能完成有效输出，任务未完成。",
            }
    return {
        "failure_stage": "Workflow",
        "failure_tool": None,
        "reason": "本次工作流未能生成有效分析结果，任务未完成。",
    }


class TaskTraceEvent(TaskScope):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    run_id: str
    attempt_no: int = Field(default=1, ge=1)
    workflow_id: str = "devpilot-analysis"
    stage: str
    event_type: str
    duration_ms: float = Field(default=0, ge=0)
    status: str
    usage: dict = Field(default_factory=dict)
    estimated_tokens: int = Field(default=0, ge=0)
    source_refs: list[str] = Field(default_factory=list)
    summary: dict = Field(default_factory=dict)
    timestamp: float = Field(default_factory=time.time)


_UNRESOLVED_NATIVE_RUN = object()


class TraceSink:
    def __init__(self, path: Path, secrets=()):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = SqliteDb(db_file=str(self.path))
        self.secrets = tuple(s for s in secrets if s)
        protect_logs(self.secrets)
        with self.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS dp_tasks (task_id TEXT PRIMARY KEY,user_id TEXT NOT NULL,project_id TEXT NOT NULL,session_id TEXT NOT NULL,status TEXT NOT NULL,outcome TEXT,started_at REAL NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS dp_trace_events (seq INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT UNIQUE NOT NULL,task_id TEXT NOT NULL,event TEXT NOT NULL)"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS dp_trace_task ON dp_trace_events(task_id,seq)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS dp_task_runs (task_id TEXT NOT NULL,attempt_no INTEGER NOT NULL,workflow_id TEXT NOT NULL,native_session_id TEXT NOT NULL,native_run_id TEXT NOT NULL UNIQUE,purpose TEXT NOT NULL,PRIMARY KEY(task_id,attempt_no))"
            )
            conn.execute(
                "INSERT OR IGNORE INTO dp_task_runs(task_id,attempt_no,workflow_id,native_session_id,native_run_id,purpose) SELECT task_id,1,'devpilot-analysis',session_id,task_id,'analysis' FROM dp_tasks WHERE NOT EXISTS (SELECT 1 FROM dp_task_runs r WHERE r.task_id=dp_tasks.task_id)"
            )

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def bind(self, scope, *, workflow_id="devpilot-analysis", native_run_id=None, attempt_no=1):
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO dp_tasks(task_id,user_id,project_id,session_id,status,outcome,started_at) VALUES (?,?,?,?,?,?,?)",
                (
                    scope.task_id,
                    scope.user_id,
                    scope.project_id,
                    scope.session_id,
                    "RUNNING",
                    None,
                    time.time(),
                ),
            )
            conn.execute(
                "INSERT INTO dp_task_runs(task_id,attempt_no,workflow_id,native_session_id,native_run_id,purpose) VALUES (?,?,?,?,?,?)",
                (
                    scope.task_id,
                    attempt_no,
                    workflow_id,
                    scope.session_id,
                    native_run_id or scope.task_id,
                    "analysis" if workflow_id == "devpilot-analysis" else "github_issue",
                ),
            )
        self.emit(scope, "Workflow", "task_started", status="running")

    def current_run(self, task_id, conn=None):
        if conn is None:
            with self.connect() as current:
                return self.current_run(task_id, current)
        cursor = conn.execute(
            "SELECT attempt_no,workflow_id,native_session_id,native_run_id,purpose FROM dp_task_runs WHERE task_id=? ORDER BY attempt_no DESC LIMIT 1",
            (task_id,),
        )
        row = cursor.fetchone()
        return dict(zip((column[0] for column in cursor.description), row)) if row else None

    def lookup(self, user_id, project_id, task_id):
        with self.connect() as conn:
            row = conn.execute(
                "SELECT session_id FROM dp_tasks WHERE task_id=? AND user_id=? AND project_id=?",
                (task_id, user_id, project_id),
            ).fetchone()
        return (
            TaskScope(user_id=user_id, project_id=project_id, session_id=row[0], task_id=task_id)
            if row
            else None
        )

    def record(self, event: TaskTraceEvent):
        expected = self.lookup(event.user_id, event.project_id, event.task_id)
        with self.connect() as conn:
            binding = conn.execute(
                "SELECT 1 FROM dp_task_runs WHERE task_id=? AND native_run_id=? AND native_session_id=? AND attempt_no=? AND workflow_id=?",
                (
                    event.task_id,
                    event.run_id,
                    event.session_id,
                    event.attempt_no,
                    event.workflow_id,
                ),
            ).fetchone()
        if expected is None or not binding:
            raise ValueError("Trace requires matching bound task scope")
        data = redact(event.model_dump(), self.secrets)
        raw = json.dumps(data, ensure_ascii=False)
        if len(raw.encode("utf-8")) > 131072:
            raise ValueError("Trace event exceeds size limit")
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
                (event.event_id, event.task_id, raw),
            )

    def emit(self, scope, stage, event_type, **kwargs):
        binding = self.current_run(scope.task_id)
        self.record(
            TaskTraceEvent(
                **scope.model_copy(
                    update={"session_id": binding["native_session_id"]}
                ).model_dump(),
                run_id=binding["native_run_id"],
                workflow_id=binding["workflow_id"],
                attempt_no=binding["attempt_no"],
                stage=stage,
                event_type=event_type,
                status=kwargs.pop("status", "succeeded"),
                **kwargs,
            )
        )

    def pause(self, scope):
        if self.lookup(scope.user_id, scope.project_id, scope.task_id) != scope:
            raise ValueError("Task scope mismatch")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            changed = conn.execute(
                "UPDATE dp_tasks SET status='PAUSED',outcome=NULL WHERE task_id=? AND status='RUNNING'",
                (scope.task_id,),
            ).rowcount
            if changed:
                binding = self.current_run(scope.task_id, conn)
                event = TaskTraceEvent(
                    **scope.model_copy(
                        update={"session_id": binding["native_session_id"]}
                    ).model_dump(),
                    run_id=binding["native_run_id"],
                    workflow_id=binding["workflow_id"],
                    attempt_no=binding["attempt_no"],
                    stage="Workflow",
                    event_type="task_paused",
                    status="paused",
                )
                conn.execute(
                    "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
                    (
                        event.event_id,
                        scope.task_id,
                        json.dumps(redact(event.model_dump(), self.secrets), ensure_ascii=False),
                    ),
                )

    def finish(self, scope, content=None, failed=False):
        # The terminal marker and status are one transaction; a failed event write
        # must not leave a completed task without a durable terminal event.
        if self.lookup(scope.user_id, scope.project_id, scope.task_id) != scope:
            raise ValueError("Task scope mismatch")
        content = content or {}
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            changed = conn.execute(
                "UPDATE dp_tasks SET status=?,outcome=? WHERE task_id=? AND status='RUNNING'",
                (
                    "ERROR" if failed else "COMPLETED",
                    "failed" if failed else content.get("outcome", "completed"),
                    scope.task_id,
                ),
            ).rowcount
            if changed:
                binding = self.current_run(scope.task_id, conn)
                started = conn.execute(
                    "SELECT started_at FROM dp_tasks WHERE task_id=?", (scope.task_id,)
                ).fetchone()[0]
                event = TaskTraceEvent(
                    **scope.model_copy(
                        update={"session_id": binding["native_session_id"]}
                    ).model_dump(),
                    run_id=binding["native_run_id"],
                    workflow_id=binding["workflow_id"],
                    attempt_no=binding["attempt_no"],
                    stage="Workflow",
                    event_type="task_failed" if failed else "task_completed",
                    status="failed" if failed else "succeeded",
                    duration_ms=max(0, (time.time() - started) * 1000),
                    summary={
                        "outcome": "failed" if failed else content.get("outcome"),
                        "task_completed": False if failed else content.get("task_completed", False),
                    },
                )
                raw = json.dumps(redact(event.model_dump(), self.secrets), ensure_ascii=False)
                conn.execute(
                    "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
                    (event.event_id, scope.task_id, raw),
                )

    def query(self, scope, task_id, after=0, *, conn=None):
        if (
            scope.task_id != task_id
            or self.lookup(scope.user_id, scope.project_id, task_id) != scope
        ):
            return None
        if conn is None:
            with self.connect() as current:
                current.execute("BEGIN")
                return self.query(scope, task_id, after, conn=current)
        row = conn.execute(
            "SELECT status,outcome FROM dp_tasks WHERE task_id=?", (task_id,)
        ).fetchone()
        binding = self.current_run(task_id, conn)
        events = [
            dict(json.loads(raw), sequence=seq)
            for seq, raw in conn.execute(
                "SELECT seq,event FROM dp_trace_events WHERE task_id=? AND seq>? ORDER BY seq",
                (task_id, after),
            )
        ]
        last = conn.execute(
            "SELECT seq,event_id FROM dp_trace_events WHERE task_id=? ORDER BY seq DESC LIMIT 1",
            (task_id,),
        ).fetchone()
        return dict(
            task_id=task_id,
            run_id=binding["native_run_id"],
            session_id=binding["native_session_id"],
            workflow_id=binding["workflow_id"],
            attempt_no=binding["attempt_no"],
            user_id=scope.user_id,
            project_id=scope.project_id,
            status=row[0],
            outcome=row[1],
            events=events,
            cursor=last[1] if last else None,
            last_sequence=last[0] if last else 0,
        )

    def event_sequence(self, scope, event_id):
        if not event_id or len(event_id) > 128 or event_id != event_id.strip():
            raise ValueError("Invalid event cursor")
        if self.lookup(scope.user_id, scope.project_id, scope.task_id) != scope:
            raise ValueError("Invalid task scope")
        with self.connect() as conn:
            row = conn.execute(
                "SELECT seq FROM dp_trace_events WHERE task_id=? AND event_id=?",
                (scope.task_id, event_id),
            ).fetchone()
        if row is None:
            raise ValueError("Event cursor does not belong to this task")
        return row[0]

    def result(self, scope, after=0, *, native_run=_UNRESOLVED_NATIVE_RUN):
        # Business state, operation ledger and events share one SQLite snapshot.
        # Native run storage is observed separately; its status is never invented.
        with self.connect() as conn:
            conn.execute("BEGIN")
            result = self.query(scope, scope.task_id, after, conn=conn)
            if result is None:
                return None
            reason_row = conn.execute(
                "SELECT json_extract(event,'$.summary.reason_code') FROM dp_trace_events "
                "WHERE task_id=? AND json_type(event,'$.summary.reason_code') IS NOT NULL "
                "AND (SELECT status FROM dp_tasks WHERE task_id=?) "
                "IN ('ERROR','CANCELLED','RECONCILIATION_REQUIRED') "
                "ORDER BY seq DESC LIMIT 1",
                (scope.task_id, scope.task_id),
            ).fetchone()
            reason = reason_row[0] if reason_row else None
            operation = None
            if result["workflow_id"] == "devpilot-publish-issue":
                tables = {
                    row[0]
                    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                if {"dp_actions", "dp_operations", "dp_operation_results"} <= tables:
                    operation = conn.execute(
                        "SELECT o.state,r.issue_number,r.issue_url,r.late_cancel,"
                        "a.action_id,a.approval_id,o.operation_id "
                        "FROM dp_actions a JOIN dp_operations o ON o.action_id=a.action_id "
                        "LEFT JOIN dp_operation_results r ON r.operation_id=o.operation_id "
                        "WHERE a.task_id=?",
                        (scope.task_id,),
                    ).fetchone()
        if result is None:
            return None
        if native_run is _UNRESOLVED_NATIVE_RUN:
            session = self.db.get_session(
                result["session_id"], session_type=SessionType.WORKFLOW, user_id=scope.user_id
            )
            run = (
                next((run for run in session.runs or [] if run.run_id == result["run_id"]), None)
                if session
                else None
            )
        else:
            # Product queries supply only the exact verified bound run. Refuse
            # a binding change instead of attaching a stale run to a fresh task.
            run = native_run
            if run is not None and (
                run.run_id != result["run_id"] or run.session_id != result["session_id"]
            ):
                return None
        native_status = getattr(run, "status", None)
        native_status = getattr(native_status, "value", native_status)
        content = run.content if run and isinstance(run.content, dict) else None
        if result["status"] not in {"COMPLETED", "ERROR"}:
            content = None
        result.update(
            content=redact(content, self.secrets),
            task_completed=bool(content and content.get("task_completed"))
            if result["status"] == "COMPLETED"
            else False,
            native_status=native_status,
            lifecycle=task_lifecycle(result["status"], result["workflow_id"]),
            is_terminal=result["status"] in {"COMPLETED", "ERROR", "CANCELLED"},
            reason_code=reason,
        )
        if result["status"] == "ERROR":
            result["content"] = {
                "outcome": "failed",
                "task_completed": False,
                "task_id": scope.task_id,
                "issues": [],
                "message": "Task execution failed",
            }
        if result["workflow_id"] == "devpilot-publish-issue":
            from devpilot.governance.contracts import GovernedTaskResult

            governed = GovernedTaskResult(
                outcome=result["outcome"],
                task_completed=result["status"] == "COMPLETED"
                and result["outcome"] == "completed"
                and bool(operation and operation[0] == "succeeded"),
                native_status=native_status,
                reason_code=reason,
                operation_state=operation[0] if operation else None,
                issue_number=operation[1] if operation else None,
                issue_url=operation[2] if operation else None,
                late_cancel=bool(operation and operation[3]),
            ).model_dump()
            result.update(governed)
            if operation:
                result.update(
                    action_id=operation[4], approval_id=operation[5], operation_id=operation[6]
                )
            # Publish results come from the ledger, never a stale native draft.
            result["content"] = (
                dict(governed, task_id=scope.task_id) if result["is_terminal"] else None
            )
        return result
