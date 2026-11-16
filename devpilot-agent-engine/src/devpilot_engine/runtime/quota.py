"""Durable per-provider-call quota requests. Unknown calls retain their reservation."""

import json
import os
import urllib.error
import urllib.request

from devpilot_engine.serialization import encode
from devpilot_engine.storage.database import database


class QuotaDenied(ValueError):
    pass


def request(operation, body):
    req = urllib.request.Request(
        os.environ["DEVPILOT_CONTROL_URL"].rstrip("/") + "/internal/v1/quota/" + operation,
        data=encode(body),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["DEVPILOT_CONTROL_TOKEN"],
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.loads(response.read(8192))
    except urllib.error.HTTPError as error:
        if operation == "reserve" and error.code in (400, 401, 403, 409, 422, 429):
            raise QuotaDenied("QUOTA_ADMISSION_REJECTED") from None
        raise


def settlement(row, usage=None):
    admitted = json.loads(row["request_json"])
    measured = usage or {"input_tokens": None, "output_tokens": None, "total_tokens": None}
    known = measured.get("total_tokens") is not None
    return {
        "schema_version": "1.0",
        "call_id": row["call_id"],
        "execution_id": row["execution_id"],
        "generation": admitted["command"]["generation"],
        "worker_id": row["worker_id"],
        "lease_epoch": row["lease_epoch"],
        "usage_status": "reported" if known else "unavailable",
        "input_tokens": measured["input_tokens"] if known else None,
        "output_tokens": measured["output_tokens"] if known else None,
    }


def reserve(call_id):
    with database() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT * FROM m6_quota_call WHERE call_id=%s", (call_id,))
        row = cursor.fetchone()
    try:
        result = request("reserve", json.loads(row["request_json"]))
        if result.get("call_id") != call_id or result.get("state") != "RESERVED":
            raise ValueError("INVALID_QUOTA_RESERVATION")
    except Exception as error:
        with database() as conn, conn.cursor() as cursor:
            denied = isinstance(error, QuotaDenied)
            cursor.execute(
                "UPDATE m6_quota_call SET reserve_state=%s,settlement_state=%s,settlement_json=%s WHERE call_id=%s",
                (
                    "DENIED" if denied else "UNKNOWN",
                    "DONE" if denied else "PENDING",
                    None if denied else encode(settlement(row)).decode(),
                    call_id,
                ),
            )
            conn.commit()
        raise
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "UPDATE m6_quota_call SET reserve_state='RESERVED' WHERE call_id=%s", (call_id,)
        )
        conn.commit()


def record(call_id, lease, usage):
    with database() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT * FROM m6_quota_call WHERE call_id=%s FOR UPDATE", (call_id,))
        row = cursor.fetchone()
        if (
            not row
            or row["execution_id"] != lease["execution_id"]
            or row["worker_id"] != lease["worker_id"]
            or row["lease_epoch"] != lease["lease_epoch"]
        ):
            raise ValueError("QUOTA_CALL_SCOPE_CONFLICT")
        current = json.loads(row["settlement_json"]) if row["settlement_json"] else None
        body = settlement(row, usage)
        if current and current["usage_status"] == "reported" and current != body:
            raise ValueError("QUOTA_SETTLEMENT_CONFLICT")
        cursor.execute(
            "UPDATE m6_quota_call SET settlement_json=%s,settlement_state='PENDING' WHERE call_id=%s",
            (encode(body).decode(), call_id),
        )
        conn.commit()
    flush(call_id)


def flush(call_id=None):
    with database() as conn, conn.cursor() as cursor:
        # Expired/finished execution cannot resume its admitted request. Keep an unknown hold.
        cursor.execute("""SELECT q.* FROM m6_quota_call q JOIN execution_job j ON q.execution_id=j.execution_id
            WHERE q.settlement_json IS NULL AND q.reserve_state<>'DENIED'
            AND (j.state<>'RUNNING' OR j.lease_until<CURRENT_TIMESTAMP(6)) LIMIT 20""")
        for row in cursor.fetchall():
            cursor.execute(
                "UPDATE m6_quota_call SET settlement_json=%s WHERE call_id=%s AND settlement_json IS NULL",
                (encode(settlement(row)).decode(), row["call_id"]),
            )
        conn.commit()
        where = " AND call_id=%s" if call_id else " AND retry_at<=CURRENT_TIMESTAMP(6)"
        cursor.execute(
            "SELECT call_id,settlement_json FROM m6_quota_call WHERE settlement_state='PENDING' AND settlement_json IS NOT NULL"
            + where
            + " LIMIT 20",
            (call_id,) if call_id else (),
        )
        rows = cursor.fetchall()
    for row in rows:
        wire = row["settlement_json"]
        try:
            request("settle", json.loads(wire))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            with database() as conn, conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE m6_quota_call SET retry_at=TIMESTAMPADD(SECOND,2,CURRENT_TIMESTAMP(6)) WHERE call_id=%s",
                    (row["call_id"],),
                )
                conn.commit()
        else:
            with database() as conn, conn.cursor() as cursor:
                # A late real usage can replace UNKNOWN while this HTTP request was in flight.
                cursor.execute(
                    "UPDATE m6_quota_call SET settlement_state='DONE' WHERE call_id=%s AND settlement_json=CAST(%s AS JSON)",
                    (row["call_id"], wire),
                )
                conn.commit()
