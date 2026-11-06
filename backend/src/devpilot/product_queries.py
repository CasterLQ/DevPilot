"""Read-only product projections over authenticated, application-bound tasks."""

import sqlite3
from contextlib import contextmanager

from agno.db.base import SessionType
from agno.run.workflow import WorkflowRunOutput
from fastapi import HTTPException

from devpilot.auth.policy import Policy
from devpilot.auth.service import AuthService
from devpilot.contracts import TaskScope
from devpilot.observability import redact, task_lifecycle
from devpilot.projects import ProjectRegistry

BOUND_TASKS = """WITH bound AS (
    SELECT t.task_id,t.user_id,t.project_id,t.session_id AS bound_session_id,
           t.started_at,t.status,b.native_run_id AS run_id,b.native_session_id AS session_id,
           b.workflow_id,
           product_summary((
               SELECT json_extract(e.event,'$.summary.plan.reason')
               FROM dp_trace_events e WHERE e.task_id=t.task_id
               AND json_extract(e.event,'$.event_type')='plan_selected'
               ORDER BY e.seq DESC LIMIT 1
           ),t.task_id) AS summary,
           MAX(t.started_at,COALESCE((
               SELECT MAX(json_extract(e.event,'$.timestamp'))
               FROM dp_trace_events e WHERE e.task_id=t.task_id
               AND json_type(e.event,'$.timestamp') IN ('integer','real')
           ),t.started_at)) AS updated_at
    FROM dp_tasks t JOIN dp_task_runs b ON b.task_id=t.task_id
    AND b.attempt_no=(SELECT MAX(r.attempt_no) FROM dp_task_runs r WHERE r.task_id=t.task_id)
    WHERE t.user_id=:user_id AND t.project_id=:project_id
)
"""

SESSION_SUMMARIES = """
, sessions AS (
    SELECT session_id,project_id,MAX(updated_at) AS updated_at,COUNT(*) AS task_count,
           (SELECT task_id FROM bound last WHERE last.session_id=first.session_id
            ORDER BY updated_at DESC,task_id DESC LIMIT 1) AS last_task_id,
           (SELECT summary FROM bound title WHERE title.session_id=first.session_id
            ORDER BY started_at ASC,task_id ASC LIMIT 1) AS title
    FROM bound first GROUP BY session_id,project_id
)
"""

TASK_VIEW_FIELDS = frozenset(
    {
        "task_id",
        "run_id",
        "session_id",
        "workflow_id",
        "attempt_no",
        "user_id",
        "project_id",
        "status",
        "outcome",
        "events",
        "cursor",
        "last_sequence",
        "content",
        "task_completed",
        "native_status",
        "lifecycle",
        "is_terminal",
        "reason_code",
        "kind",
        "operation_state",
        "issue_number",
        "issue_url",
        "late_cancel",
        "action_id",
        "approval_id",
        "operation_id",
    }
)


class ProductQueries:
    def __init__(self, settings, sink):
        self.sink = sink
        self.registry = ProjectRegistry(settings)
        self.policy = Policy(AuthService(settings.db_file))

    def _summary(self, reason, task_id):
        text = reason if isinstance(reason, str) and reason.strip() else task_id
        return " ".join(redact(text, self.sink.secrets).split())[:160]

    @contextmanager
    def _snapshot(self, principal, project_id):
        try:
            self.registry.get(project_id)
        except ValueError:
            raise HTTPException(404, "Not found") from None
        with self.sink.connect() as conn:
            conn.row_factory = sqlite3.Row
            conn.create_function("product_summary", 2, self._summary)
            conn.create_function("product_casefold", 1, str.casefold)
            conn.create_function("product_lifecycle", 2, task_lifecycle)
            conn.execute("BEGIN")
            self.policy.authorize(
                principal, project_id, "tasks.read", owner_id=principal.user_id, conn=conn
            )
            yield conn
        # Recheck in a fresh snapshot before returning a page assembled by multiple reads.
        self.policy.authorize(principal, project_id, "tasks.read", owner_id=principal.user_id)

    def _native_run(self, row, legacy_sessions):
        native = self.sink.db.get_run(row["run_id"], deserialize=False)
        if native is not None:
            if (native.get("user_id"), native.get("session_id"), native.get("run_type")) != (
                row["user_id"],
                row["session_id"],
                "workflow",
            ) or native.get("workflow_id") not in (None, row["workflow_id"]):
                return None
            data = native.get("run_data")
            if not isinstance(data, dict) or (
                data.get("run_id") != row["run_id"]
                or data.get("session_id") != row["session_id"]
                or data.get("user_id") not in (None, row["user_id"])
                or data.get("workflow_id") not in (None, row["workflow_id"])
            ):
                return None
            return WorkflowRunOutput.from_dict(data)
        # Legacy runs may still live in a session blob. Read that scoped session
        # at most once per request; modern runs always use the indexed path.
        key = (row["user_id"], row["session_id"])
        if key not in legacy_sessions:
            session = self.sink.db.get_session(
                row["session_id"], session_type=SessionType.WORKFLOW, user_id=row["user_id"]
            )
            legacy_sessions[key] = (
                {run.run_id: run for run in session.runs or []} if session else {}
            )
        run = legacy_sessions[key].get(row["run_id"])
        if run and (
            run.session_id != row["session_id"]
            or run.user_id not in (None, row["user_id"])
            or run.workflow_id not in (None, row["workflow_id"])
        ):
            return None
        return run

    def _view(self, row, native_run, *, full_events):
        scope = TaskScope(
            user_id=row["user_id"],
            project_id=row["project_id"],
            session_id=row["bound_session_id"],
            task_id=row["task_id"],
        )
        view = self.sink.result(scope, after=0 if full_events else 2**63 - 1, native_run=native_run)
        if view is None or (view["run_id"], view["session_id"]) != (
            row["run_id"],
            row["session_id"],
        ):
            raise HTTPException(409, "Task binding changed; reload history")
        return {key: value for key, value in view.items() if key in TASK_VIEW_FIELDS}

    def _message(self, row, native_run):
        if (
            row["workflow_id"] != "devpilot-analysis"
            or native_run is None
            or native_run.workflow_id != "devpilot-analysis"
        ):
            return None
        value = native_run.input
        return (
            redact(value, self.sink.secrets)
            if isinstance(value, str) and len(value) <= 8000
            else None
        )

    def tasks(
        self,
        principal,
        project_id,
        *,
        limit=20,
        offset=0,
        q=None,
        lifecycle=None,
        workflow_id=None,
        started_from=None,
        started_before=None,
    ):
        params = {
            "user_id": principal.user_id,
            "project_id": project_id,
            "limit": limit,
            "offset": offset,
            "q": (q or "").strip().casefold(),
            "lifecycle": lifecycle,
            "workflow_id": workflow_id,
            "started_from": started_from,
            "started_before": started_before,
        }
        where = """WHERE
            (instr(product_casefold(task_id),:q)>0 OR instr(product_casefold(summary),:q)>0)
            AND (:lifecycle IS NULL OR product_lifecycle(status,workflow_id)=:lifecycle)
            AND (:workflow_id IS NULL OR workflow_id=:workflow_id)
            AND (:started_from IS NULL OR started_at>=:started_from)
            AND (:started_before IS NULL OR started_at<:started_before)
        """
        with self._snapshot(principal, project_id) as conn:
            total = conn.execute(
                BOUND_TASKS + "SELECT COUNT(*) FROM bound " + where, params
            ).fetchone()[0]
            rows = conn.execute(
                BOUND_TASKS
                + "SELECT * FROM bound "
                + where
                + " ORDER BY started_at DESC,task_id DESC LIMIT :limit OFFSET :offset",
                params,
            ).fetchall()
            items = []
            legacy_sessions = {}
            for row in rows:
                native = self._native_run(row, legacy_sessions)
                view = self._view(row, native, full_events=False)
                if lifecycle is not None and view["lifecycle"] != lifecycle:
                    raise HTTPException(409, "Task state changed; reload tasks")
                items.append(
                    {
                        **{
                            key: view[key]
                            for key in (
                                "task_id",
                                "run_id",
                                "session_id",
                                "project_id",
                                "workflow_id",
                                "status",
                                "lifecycle",
                            )
                        },
                        "started_at": row["started_at"],
                        "summary": row["summary"],
                    }
                )
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def sessions(self, principal, project_id, *, limit=20, offset=0, q=None):
        params = {
            "user_id": principal.user_id,
            "project_id": project_id,
            "limit": limit,
            "offset": offset,
            "q": (q or "").strip().casefold(),
        }
        where = (
            "WHERE instr(product_casefold(session_id),:q)>0 OR instr(product_casefold(title),:q)>0"
        )
        with self._snapshot(principal, project_id) as conn:
            sql = BOUND_TASKS + SESSION_SUMMARIES
            total = conn.execute(sql + "SELECT COUNT(*) FROM sessions " + where, params).fetchone()[
                0
            ]
            rows = conn.execute(
                sql
                + "SELECT * FROM sessions "
                + where
                + " ORDER BY updated_at DESC,session_id DESC LIMIT :limit OFFSET :offset",
                params,
            ).fetchall()
        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    def session(self, principal, project_id, session_id, *, limit=20, offset=0):
        params = {
            "user_id": principal.user_id,
            "project_id": project_id,
            "session_id": session_id,
            "limit": limit,
            "offset": offset,
        }
        with self._snapshot(principal, project_id) as conn:
            total = conn.execute(
                BOUND_TASKS + "SELECT COUNT(*) FROM bound WHERE session_id=:session_id", params
            ).fetchone()[0]
            if not total:
                raise HTTPException(404, "Session not found")
            rows = conn.execute(
                BOUND_TASKS + "SELECT * FROM bound WHERE session_id=:session_id "
                "ORDER BY started_at ASC,task_id ASC LIMIT :limit OFFSET :offset",
                params,
            ).fetchall()
            items = []
            legacy_sessions = {}
            for row in rows:
                native = self._native_run(row, legacy_sessions)
                items.append(
                    {
                        "task": self._view(row, native, full_events=True),
                        "user_message": self._message(row, native),
                    }
                )
        return {
            "session_id": session_id,
            "project_id": project_id,
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }
