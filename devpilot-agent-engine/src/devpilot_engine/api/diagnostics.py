"""Project-scoped operational counts, without prompt/message or credential payloads."""

from devpilot_engine.storage.database import database


def read(scope):
    args = (scope["tenant_id"], scope["project_id"])
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT state,COUNT(*) AS count,SUM(state='RUNNING' AND lease_until<CURRENT_TIMESTAMP(6)) AS expired_running FROM execution_job WHERE tenant_id=%s AND project_id=%s GROUP BY state",
            args,
        )
        jobs = cursor.fetchall()
        cursor.execute(
            "SELECT o.status,COUNT(*) AS count FROM engine_event o JOIN execution_job j ON o.execution_id=j.execution_id WHERE j.tenant_id=%s AND j.project_id=%s GROUP BY o.status",
            args,
        )
        outbox = cursor.fetchall()
        cursor.execute(
            "SELECT q.reserve_state,q.settlement_state,COUNT(*) AS count FROM m6_quota_call q JOIN execution_job j ON q.execution_id=j.execution_id WHERE j.tenant_id=%s AND j.project_id=%s GROUP BY q.reserve_state,q.settlement_state",
            args,
        )
        quota = cursor.fetchall()
    return {"executions": jobs, "outbox": outbox, "quota_delivery": quota}
