"""Subprocess probes for actual engine leases and durable quota delivery; no model calls."""

import json
import os
import sys
from types import SimpleNamespace

from devpilot_engine.runtime import quota
from devpilot_engine.runtime.authorization import authorize
from devpilot_engine.runtime.guard import ExecutionGuard
from devpilot_engine.storage.database import database
from devpilot_engine.storage.execution_repository import ExecutionRepository

data = json.load(sys.stdin)
repo = ExecutionRepository()
if data["op"] == "lease":
    command = data["command"]
    repo.accept(command)
    lease = repo.claim(command["execution_id"], "m6-worker")
    assert repo.start(lease)
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "UPDATE execution_job SET lease_until=TIMESTAMPADD(SECOND,180,CURRENT_TIMESTAMP(6)) WHERE execution_id=%s",
            (lease["execution_id"],),
        )
        conn.commit()
    print(json.dumps({"worker_id": lease["worker_id"], "lease_epoch": lease["lease_epoch"]}))
elif data["op"] == "record":
    command = data["command"]
    lease = repo.get(command["execution_id"])
    guard = ExecutionGuard(command, lease, repo, authorize, provider="fixture", max_calls=8)
    call = guard.admit("M6Fixture")
    if data.get("crash"):
        print(json.dumps({"call_id": call}), flush=True)
        os._exit(71)
    original = os.environ["DEVPILOT_CONTROL_URL"]
    os.environ["DEVPILOT_CONTROL_URL"] = "http://127.0.0.1:1"
    guard.record(
        "M6Fixture", call, SimpleNamespace(response_usage={"input_tokens": 9, "output_tokens": 3})
    )
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT settlement_state,settlement_json FROM m6_quota_call WHERE call_id=%s", (call,)
        )
        pending = cursor.fetchone()
    assert pending["settlement_state"] == "PENDING"
    os.environ["DEVPILOT_CONTROL_URL"] = original
    quota.flush(call)
    with database() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT settlement_state FROM m6_quota_call WHERE call_id=%s", (call,))
        assert cursor.fetchone()["settlement_state"] == "DONE"
    print(json.dumps({"call_id": call, "usage_persisted_during_outage_then_settled": True}))
elif data["op"] == "flush":
    quota.flush(data["call_id"])
    print(json.dumps({"flushed": True}))
elif data["op"] == "cache_loss":
    import redis

    client = redis.Redis(
        host=os.environ["DEVPILOT_REDIS_HOST"], password=os.environ["DEVPILOT_REDIS_PASSWORD"]
    )
    for key in data["keys"]:
        assert key.startswith("devpilot:m6:quota:")
    client.delete(*data["keys"])
    print(json.dumps({"deleted_exact_keys": len(data["keys"])}))
