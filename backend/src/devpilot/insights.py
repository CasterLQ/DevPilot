"""Single-snapshot product statistics, scoped to the authenticated principal."""

import sqlite3
import time
from collections import Counter
from contextlib import contextmanager

from fastapi import HTTPException

from devpilot.auth.policy import PERMISSIONS
from devpilot.insight_metrics import aggregate, trend
from devpilot.observability import task_lifecycle
from devpilot.product_queries import ProductQueries

LIFECYCLES = (
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    "paused",
    "waiting_approval",
    "recovering",
    "cancel_requested",
    "reconciliation_required",
)

LATEST_TASKS = """WITH selected AS (
    SELECT t.task_id,t.user_id,t.project_id,t.started_at,t.status,t.outcome,
           r.native_run_id AS run_id,r.native_session_id AS session_id,
           r.workflow_id,r.attempt_no
    FROM dp_tasks t JOIN dp_task_runs r ON r.task_id=t.task_id
    AND r.attempt_no=(SELECT MAX(b.attempt_no) FROM dp_task_runs b WHERE b.task_id=t.task_id)
    WHERE t.user_id=:user_id AND t.project_id=:project_id
    AND (:started_from IS NULL OR t.started_at>=:started_from)
    AND (:started_before IS NULL OR t.started_at<:started_before)
    AND (:workflow_id IS NULL OR r.workflow_id=:workflow_id)
) """

MATCHING_EVENT = """
    e.task_id=t.task_id AND json_extract(e.event,'$.task_id')=t.task_id
    AND json_extract(e.event,'$.user_id')=t.user_id
    AND json_extract(e.event,'$.project_id')=t.project_id
    AND json_extract(e.event,'$.run_id')=t.run_id
    AND json_extract(e.event,'$.session_id')=t.session_id
    AND json_extract(e.event,'$.workflow_id')=t.workflow_id
    AND json_extract(e.event,'$.attempt_no')=t.attempt_no
    AND json_extract(e.event,'$.event_id')=e.event_id
"""


class Insights:
    def __init__(self, settings, sink):
        self.product = ProductQueries(settings, sink)
        self.sink = sink
        self.policy = self.product.policy

    def _scope(self, conn, principal, project_id, *, require_tasks=False):
        self.policy.auth.validate_principal(principal, conn=conn)
        roles = tuple(
            row[0]
            for row in conn.execute(
                "SELECT role FROM dp_auth_roles WHERE user_id=? AND project_id=? ORDER BY role",
                (principal.user_id, project_id),
            )
        )
        permissions = set().union(*(PERMISSIONS.get(role, set()) for role in roles))
        if require_tasks or "tasks.read" in permissions:
            self.policy.authorize(principal, project_id, "tasks.read", conn=conn)
        else:
            self.policy.authorize(principal, project_id, "approvals.read", conn=conn)
        return {
            "roles": roles,
            "version": self.policy.auth.authorization_version(project_id, conn),
            "tasks": "tasks.read" in permissions,
            "approvals": "approvals.read" in permissions,
            "all_owners": "approver" in roles,
        }

    def _verify_scope(self, principal, project_id, scope):
        with self.sink.connect() as conn:
            conn.execute("BEGIN")
            current = self._scope(conn, principal, project_id)
        if current != scope:
            raise HTTPException(409, "Authorization scope changed; reload insights")

    @contextmanager
    def _snapshot(self, principal, project_id, *, require_tasks=False):
        try:
            self.product.registry.get(project_id)
        except ValueError:
            raise HTTPException(404, "Not found") from None
        with self.sink.connect() as conn:
            conn.row_factory = sqlite3.Row
            conn.create_function("product_summary", 2, self.product._summary)
            conn.execute("BEGIN")
            scope = self._scope(conn, principal, project_id, require_tasks=require_tasks)
            yield conn, scope, time.time()
        self._verify_scope(principal, project_id, scope)

    def _tasks(self, conn, params):
        return [
            dict(row)
            for row in conn.execute(
                LATEST_TASKS + "SELECT t.*,product_summary((SELECT "
                "json_extract(e.event,'$.summary.plan.reason') FROM dp_trace_events e WHERE "
                + MATCHING_EVENT
                + " AND json_extract(e.event,'$.event_type')='plan_selected' ORDER BY e.seq DESC LIMIT 1),t.task_id) AS summary "
                "FROM selected t ORDER BY t.started_at DESC,t.task_id DESC",
                params,
            )
        ]

    def _pending_count(self, conn, principal, project_id, scope):
        if not scope["approvals"]:
            return None
        count = conn.execute(
            "SELECT COUNT(*) FROM dp_actions a JOIN dp_action_guards g ON g.action_id=a.action_id "
            "AND g.project_id=a.project_id AND g.requester_id=a.user_id "
            "WHERE a.project_id=? AND (?=1 OR a.user_id=?) AND g.state='pending'",
            (project_id, scope["all_owners"], principal.user_id),
        ).fetchone()[0]
        return {
            "count": count,
            "state": "pending",
            "scope": "project" if scope["all_owners"] else "own",
            "time_basis": "current_all_time",
        }

    @staticmethod
    def _params(principal, project_id, started_from, started_before, workflow_id=None):
        return {
            "user_id": principal.user_id,
            "project_id": project_id,
            "started_from": started_from,
            "started_before": started_before,
            "workflow_id": workflow_id,
        }

    @staticmethod
    def _metadata(project_id, generated_at, started_from, started_before):
        return {
            "project_id": project_id,
            "generated_at": generated_at,
            "time_basis": "task_started_at",
            "window": {"started_from": started_from, "started_before": started_before},
        }

    def dashboard(self, principal, project_id, *, started_from=None, started_before=None):
        params = self._params(principal, project_id, started_from, started_before)
        with self._snapshot(principal, project_id) as (conn, scope, generated_at):
            tasks = self._tasks(conn, params) if scope["tasks"] else None
            counts, recent = None, None
            if tasks is not None:
                counts = Counter(task_lifecycle(t["status"], t["workflow_id"]) for t in tasks)
                counts = {
                    "total": len(tasks),
                    "by_lifecycle": {key: counts[key] for key in LIFECYCLES},
                }
                recent = [
                    {
                        **{
                            key: t[key]
                            for key in (
                                "task_id",
                                "run_id",
                                "session_id",
                                "project_id",
                                "workflow_id",
                                "status",
                                "started_at",
                                "summary",
                            )
                        },
                        "lifecycle": task_lifecycle(t["status"], t["workflow_id"]),
                    }
                    for t in tasks[:8]
                ]
            result = {
                **self._metadata(project_id, generated_at, started_from, started_before),
                "task_counts": counts,
                "recent_tasks": recent,
                "pending_approvals": self._pending_count(conn, principal, project_id, scope),
            }
        return result

    def _events(self, conn, params):
        # SQL projects only metric inputs. Native messages, context and model outputs never load here.
        return [
            dict(row)
            for row in conn.execute(
                LATEST_TASKS + "SELECT t.task_id,e.seq,"
                "json_extract(e.event,'$.event_type') AS event_type,"
                "json_extract(e.event,'$.status') AS status,"
                "CASE WHEN json_type(e.event,'$.timestamp') IN ('integer','real') THEN "
                "json_extract(e.event,'$.timestamp') ELSE NULL END AS timestamp,"
                "CASE WHEN json_type(e.event,'$.duration_ms') IN ('integer','real') THEN "
                "json_extract(e.event,'$.duration_ms') ELSE NULL END AS duration_ms,"
                "CASE WHEN json_type(e.event,'$.usage.total_tokens')='integer' THEN "
                "json_extract(e.event,'$.usage.total_tokens') ELSE NULL END AS total_tokens,"
                "json_extract(e.event,'$.summary.tool') AS tool,"
                "json_extract(e.event,'$.summary.transport') AS transport,"
                "json_extract(e.event,'$.summary.server_id') AS server_id,"
                "json_extract(e.event,'$.summary.measurement') AS measurement "
                "FROM selected t JOIN dp_trace_events e ON " + MATCHING_EVENT + " "
                "WHERE json_extract(e.event,'$.event_type') IN "
                "('tool_completed','tool_failed','model_completed','model_failed',"
                "'task_completed','task_failed','task_cancelled') ORDER BY e.seq",
                params,
            )
        ]

    def summary(
        self, principal, project_id, *, workflow_id=None, started_from=None, started_before=None
    ):
        params = self._params(principal, project_id, started_from, started_before, workflow_id)
        with self._snapshot(principal, project_id, require_tasks=True) as (
            conn,
            scope,
            generated_at,
        ):
            tasks = self._tasks(conn, params)
            events = self._events(conn, params)
            metadata = self._metadata(project_id, generated_at, started_from, started_before)
            result = {
                **metadata,
                "workflow_id": workflow_id,
                **aggregate(tasks, events),
                "provider_request_count": None,
                "cost": None,
                "trend": trend(tasks, events, metadata["window"]),
            }
        return result
