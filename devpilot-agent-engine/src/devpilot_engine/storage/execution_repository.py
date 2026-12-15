"""Transactional command admission, execution leases and terminal commits."""

import hashlib
import os
import uuid
from pathlib import Path

from devpilot_contracts import ContractValidator

from devpilot_engine.analysis.tracing import format_traceparent, parse_traceparent
from devpilot_engine.messaging.events import append_event
from devpilot_engine.messaging.outbox_wake import notify_outbox_ready
from devpilot_engine.serialization import encode
from devpilot_engine.storage.database import database


class ExecutionRepository:
    schema_dir = Path(__file__).resolve().parents[1] / "schemas"

    def __init__(self):
        self.validator = ContractValidator(self.schema_dir)
        self.lease_seconds = int(os.getenv("DEVPILOT_LEASE_SECONDS", "15"))

    def get(self, execution_id):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT * FROM execution_job WHERE execution_id=%s", (execution_id,))
            return cursor.fetchone()

    def accept(self, command, traceparent=None):
        kind = (
            "cancel-requested"
            if command["message_type"].startswith("execution.cancel")
            else "analysis-requested"
        )
        self.validator.validate(kind, encode(command))
        semantic = {key: value for key, value in command.items() if key != "message_id"}
        digest = hashlib.sha256(encode(semantic)).hexdigest()
        message_hash = hashlib.sha256(encode(command)).hexdigest()
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT payload_hash FROM engine_inbox WHERE message_id=%s FOR UPDATE",
                (command["message_id"],),
            )
            inbox = cursor.fetchone()
            if inbox:
                if inbox["payload_hash"] != message_hash:
                    raise ValueError("MESSAGE_CONFLICT")
                return "DUPLICATE"
            cursor.execute(
                "SELECT * FROM execution_job WHERE execution_id=%s FOR UPDATE",
                (command["execution_id"],),
            )
            row = cursor.fetchone()
            if row:
                if any(
                    row[key] != command[key]
                    for key in ("tenant_id", "project_id", "task_id", "generation")
                ):
                    raise ValueError("SCOPE_CONFLICT")
                if kind == "analysis-requested" and row["command_hash"] != digest:
                    raise ValueError("EXECUTION_CONFLICT")
            else:
                cursor.execute(
                    """INSERT INTO execution_job(execution_id,tenant_id,project_id,task_id,generation,command_hash,command_json)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    tuple(
                        command[k]
                        for k in (
                            "execution_id",
                            "tenant_id",
                            "project_id",
                            "task_id",
                            "generation",
                        )
                    )
                    + (digest, encode(command).decode("utf-8")),
                )
                cursor.execute(
                    "SELECT * FROM execution_job WHERE execution_id=%s FOR UPDATE",
                    (command["execution_id"],),
                )
                row = cursor.fetchone()
                if kind == "analysis-requested":
                    self._event(cursor, row, "accepted", {})
            if kind == "cancel-requested" and row["state"] in ("ACCEPTED", "CLAIMED", "RUNNING"):
                cursor.execute(
                    "UPDATE execution_job SET state='CANCELLED' WHERE execution_id=%s",
                    (row["execution_id"],),
                )
                self._event(
                    cursor,
                    row,
                    "cancelled",
                    {"reason": command["payload"]["reason"], "task_completed": False},
                )
            cursor.execute(
                "INSERT INTO engine_inbox VALUES (%s,%s)", (command["message_id"], message_hash)
            )
            parsed_tp = parse_traceparent(traceparent)
            if parsed_tp is not None:
                cursor.execute(
                    """INSERT INTO engine_trace_context(execution_id, traceparent) VALUES (%s,%s)
                    ON DUPLICATE KEY UPDATE traceparent=VALUES(traceparent), updated_at=CURRENT_TIMESTAMP(6)""",
                    (command["execution_id"], format_traceparent(*parsed_tp)),
                )
            connection.commit()
            notify_outbox_ready()
            return "ACCEPTED"

    def get_traceparent(self, execution_id):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT traceparent FROM engine_trace_context WHERE execution_id=%s",
                (execution_id,),
            )
            row = cursor.fetchone()
            return row["traceparent"] if row else None

    def claim(self, execution_id=None, worker_id=None):
        worker_id = worker_id or str(uuid.uuid4())
        with database() as connection, connection.cursor() as cursor:
            where = " AND execution_id=%s" if execution_id else ""
            cursor.execute(
                """SELECT * FROM execution_job WHERE
                (state='ACCEPTED' OR (state='CLAIMED' AND lease_until<CURRENT_TIMESTAMP(6)))"""
                + where
                + " ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED",
                (execution_id,) if execution_id else (),
            )
            row = cursor.fetchone()
            if not row:
                return None
            cursor.execute(
                """UPDATE execution_job SET state='CLAIMED',worker_id=%s,lease_epoch=lease_epoch+1,
                lease_until=TIMESTAMPADD(SECOND,%s,CURRENT_TIMESTAMP(6)) WHERE execution_id=%s""",
                (worker_id, self.lease_seconds, row["execution_id"]),
            )
            connection.commit()
            return self.get(row["execution_id"])

    def start(self, lease):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """UPDATE execution_job SET state='RUNNING' WHERE execution_id=%s AND state='CLAIMED'
                AND worker_id=%s AND lease_epoch=%s AND lease_until>CURRENT_TIMESTAMP(6)""",
                (lease["execution_id"], lease["worker_id"], lease["lease_epoch"]),
            )
            if cursor.rowcount != 1:
                return False
            cursor.execute(
                "SELECT * FROM execution_job WHERE execution_id=%s FOR UPDATE",
                (lease["execution_id"],),
            )
            self._event(cursor, cursor.fetchone(), "started", {"native_run_id": None})
            connection.commit()
            notify_outbox_ready()
            return True

    def heartbeat(self, lease):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """UPDATE execution_job SET lease_until=TIMESTAMPADD(SECOND,%s,CURRENT_TIMESTAMP(6))
                WHERE execution_id=%s AND state='RUNNING' AND worker_id=%s AND lease_epoch=%s
                  AND lease_until>CURRENT_TIMESTAMP(6)""",
                (
                    self.lease_seconds,
                    lease["execution_id"],
                    lease["worker_id"],
                    lease["lease_epoch"],
                ),
            )
            connection.commit()
            return cursor.rowcount == 1

    def finish(self, lease, outcome, error_code="EXECUTION_ERROR", *, report_data=None):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT * FROM execution_job WHERE execution_id=%s AND state='RUNNING' AND worker_id=%s
                AND lease_epoch=%s AND lease_until>CURRENT_TIMESTAMP(6) FOR UPDATE""",
                (lease["execution_id"], lease["worker_id"], lease["lease_epoch"]),
            )
            row = cursor.fetchone()
            if not row:
                return False
            if outcome == "execution_error":
                state = "FAILED"
                self._event(
                    cursor,
                    row,
                    "failed",
                    {
                        "outcome": outcome,
                        "task_completed": False,
                        "error_code": error_code,
                        "message": "Controlled stub execution failed",
                    },
                )
                cursor.execute(
                    "DELETE FROM m3_memory_stage WHERE execution_id=%s", (row["execution_id"],)
                )
            elif outcome == "cancelled":
                state = "CANCELLED"
                self._event(
                    cursor,
                    row,
                    "cancelled",
                    {"reason": "authorization_revoked", "task_completed": False},
                )
                cursor.execute(
                    "DELETE FROM m3_memory_stage WHERE execution_id=%s", (row["execution_id"],)
                )
            else:
                state = "SUCCEEDED"
                report = encode(
                    report_data
                    if report_data is not None
                    else {
                        "executor_mode": "stub",
                        "execution_id": row["execution_id"],
                        "outcome": outcome,
                        "summary": "Controlled M2 fixture result",
                    }
                )
                if len(report) > 16777216:
                    raise ValueError("REPORT_TOO_LARGE")
                if report_data is not None:
                    from devpilot_engine.storage.analysis import promote_memory

                    promote_memory(cursor, row["execution_id"])
                    cursor.execute(
                        "UPDATE m3_native_binding SET application_committed=true WHERE execution_id=%s AND verified=true",
                        (row["execution_id"],),
                    )
                    if cursor.rowcount != 1:
                        raise ValueError("NATIVE_RUN_NOT_VERIFIED")
                artifact_id = "artifact-" + str(uuid.uuid4())
                digest = hashlib.sha256(report).hexdigest()
                cursor.execute(
                    "INSERT INTO engine_artifact VALUES (%s,%s,%s,%s)",
                    (artifact_id, row["execution_id"], digest, report),
                )
                reference = {
                    "artifact_id": artifact_id,
                    "sha256": digest,
                    "size_bytes": len(report),
                    "content_type": "application/json",
                }
                self._event(cursor, row, "report_ready", {"report_ref": reference})
                self._event(
                    cursor,
                    row,
                    "finished",
                    {
                        "outcome": outcome,
                        "task_completed": outcome == "completed",
                        "report_ref": reference,
                    },
                )
            cursor.execute(
                "UPDATE execution_job SET state=%s WHERE execution_id=%s",
                (state, row["execution_id"]),
            )
            connection.commit()
            notify_outbox_ready()
            return True

    def check_lease(self, lease):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT execution_id FROM execution_job WHERE execution_id=%s AND worker_id=%s
                AND lease_epoch=%s AND state='RUNNING' AND lease_until>CURRENT_TIMESTAMP(6)""",
                (lease["execution_id"], lease["worker_id"], lease["lease_epoch"]),
            )
            if cursor.fetchone() is None:
                raise ValueError("STALE_EXECUTION_LEASE")

    def emit(self, lease, event_type, payload):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT * FROM execution_job WHERE execution_id=%s AND worker_id=%s
                AND lease_epoch=%s AND state='RUNNING' AND lease_until>CURRENT_TIMESTAMP(6) FOR UPDATE""",
                (lease["execution_id"], lease["worker_id"], lease["lease_epoch"]),
            )
            row = cursor.fetchone()
            if row is None:
                raise ValueError("STALE_EXECUTION_LEASE")
            self._event(cursor, row, event_type, payload)
            connection.commit()
            notify_outbox_ready()

    def reap(self):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM execution_job WHERE state='RUNNING' AND lease_until<CURRENT_TIMESTAMP(6) LIMIT 20 FOR UPDATE SKIP LOCKED"
            )
            rows = cursor.fetchall()
            for row in rows:
                cursor.execute(
                    "UPDATE execution_job SET state='LOST' WHERE execution_id=%s",
                    (row["execution_id"],),
                )
                self._event(
                    cursor,
                    row,
                    "lost",
                    {
                        "error_code": "EXECUTION_LOST",
                        "message": "Running worker lease expired",
                        "task_completed": False,
                    },
                )
                cursor.execute(
                    "DELETE FROM m3_memory_stage WHERE execution_id=%s", (row["execution_id"],)
                )
            connection.commit()
            if rows:
                notify_outbox_ready()

    def _event(self, cursor, row, name, payload):
        append_event(cursor, row, name, payload, self.validator)

    def record_tool(self, lease, scope, stage, event, values):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT execution_id FROM execution_job WHERE execution_id=%s AND worker_id=%s AND lease_epoch=%s AND state='RUNNING' AND lease_until>CURRENT_TIMESTAMP(6) FOR UPDATE",
                (lease["execution_id"], lease["worker_id"], lease["lease_epoch"]),
            )
            if cursor.fetchone() is None:
                raise ValueError("STALE_EXECUTION_LEASE")
            cursor.execute(
                "INSERT INTO m4_tool_call(event_id,execution_id,tenant_id,project_id,user_id,task_id,stage,tool,status,duration_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    "call-" + str(uuid.uuid4()),
                    lease["execution_id"],
                    scope.tenant_id,
                    scope.project_id,
                    scope.user_id,
                    lease["task_id"],
                    stage,
                    values.get("summary", {}).get("tool", "readonly_tool"),
                    "succeeded" if event == "tool_completed" else "failed",
                    max(0, int(values.get("duration_ms", 0))),
                ),
            )
            connection.commit()
