"""Focused Mapper migration chain: real services with mock model, without stopping shared workers."""

import argparse
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--idempotency-key", help="Resume checks on this script's previously admitted task")
    args = parser.parse_args()
    private = ROOT / "deploy/m1/runtime"
    secret = json.loads((private / "credentials.json").read_text())
    token = secret["access_token"]
    evidence = {"checks": [], "paid_model_calls": 0, "github_writes": 0}

    def run(command, **kw):
        return subprocess.check_output(command, cwd=ROOT, text=True, timeout=30, **kw).strip()

    def sql(query):
        return run(
            ["docker", "exec", "-i", args.project + "-mysql-1", "sh", "-c",
             'MYSQL_PWD=$(cat /run/secrets/mysql_root_password) exec mysql -uroot -N -B'],
            input=query,
        )

    def request(path, data=None, *, key=None, headers=None, raw=False, method=None):
        heads = {"Authorization": "Bearer " + token, "Content-Type": "application/json", **(headers or {})}
        if key:
            heads["Idempotency-Key"] = key
        req = urllib.request.Request(
            "http://127.0.0.1:38080/api/v1" + path,
            None if data is None else json.dumps(data).encode(), heads, method=method,
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            value = response.read()
            return value if raw else json.loads(value)

    def wait(check, seconds=90):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            result = check()
            if result:
                return result
            time.sleep(0.25)
        raise AssertionError("Timed out waiting for this task")

    def mark(name):
        evidence["checks"].append(name)
        print("PASS", name, flush=True)

    assert run(["docker", "exec", args.project + "-agent-worker-1", "python", "-c",
                'import os;print(os.getenv("MODEL_PROVIDER","mock"))']) == "mock"
    key = args.idempotency_key or "mybatis-phase2-" + uuid.uuid4().hex
    assert key.startswith("mybatis-phase2-") and len(key) == 47
    uuid.UUID(key.removeprefix("mybatis-phase2-"))
    evidence["reused_admission"] = args.idempotency_key is not None
    body = {"project_id": "devpilot", "message": "使用项目知识和只读工具分析 DevPilot 架构，生成带来源的报告。"}
    with ThreadPoolExecutor(max_workers=2) as executor:
        receipts = list(executor.map(lambda _: request("/tasks", body, key=key), range(2)))
    assert receipts[0] == receipts[1]
    receipt = receipts[0]
    task, execution = receipt["task_id"], receipt["execution_id"]
    assert sql(f"SELECT COUNT(*) FROM devpilot_control.analysis_task WHERE task_id='{task}'") == "1"
    mark("concurrent_idempotent_admission")

    def terminal():
        current = request("/tasks/" + task)
        return current if current["lifecycle"] in ("SUCCEEDED", "FAILED", "CANCELLED") else None

    state = wait(terminal)
    assert state["lifecycle"] == "SUCCEEDED" and state["task_completed"], state
    assert state["event_coverage"] == "complete", state
    report = request("/tasks/" + task + "/report", raw=True)
    reference = state["report_ref"]
    assert hashlib.sha256(report).hexdigest() == reference["sha256"]
    assert len(report) == reference["size_bytes"]
    assert report == bytes.fromhex(sql(f"SELECT HEX(body) FROM devpilot_control.analysis_report WHERE execution_id='{execution}'"))
    mark("java_mq_agno_projection_report_and_exact_blob_hash")

    def stream(cursor=None):
        heads = {"Authorization": "Bearer " + token}
        if cursor:
            heads["Last-Event-ID"] = cursor
        return urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:38080/api/v1/tasks/{task}/stream", headers=heads), timeout=10)

    def first_event(response):
        with response:
            for line in response:
                if line.startswith(b"data:"):
                    return json.loads(line[5:])
        raise AssertionError("No persisted SSE event")

    first = first_event(stream())
    resumed = first_event(stream(first["event_id"]))
    assert resumed["task_sequence"] > first["task_sequence"]
    mark("persisted_sse_cursor_reconnect")

    calls = sql(f"SELECT COUNT(*) FROM devpilot_engine.m3_model_call WHERE execution_id='{execution}'")
    command = sql(f"SELECT HEX(payload) FROM devpilot_control.outbox_event WHERE task_id='{task}' AND routing_key='analysis.requested.v1'")
    message = sql(f"SELECT message_id FROM devpilot_control.outbox_event WHERE task_id='{task}' AND routing_key='analysis.requested.v1'")
    sql(f"UPDATE devpilot_control.outbox_event SET status='CLAIMED',claim_token='phase2-expired',claim_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE message_id='{message}'")
    wait(lambda: sql(f"SELECT status FROM devpilot_control.outbox_event WHERE message_id='{message}'") == "SENT")
    assert sql(f"SELECT HEX(payload) FROM devpilot_control.outbox_event WHERE message_id='{message}'") == command
    time.sleep(1)
    assert sql(f"SELECT COUNT(*) FROM devpilot_engine.m3_model_call WHERE execution_id='{execution}'") == calls
    mark("expired_outbox_claim_replays_same_message_without_model_reexecution")
    request("/conversations/" + receipt["session_id"] + "?project_id=devpilot", method="DELETE")
    evidence.update(task_id=task, execution_id=execution, model_calls=int(calls), report_sha256=reference["sha256"],
                    cleanup="created_conversation_soft_deleted_task_audit_retained")
    (private / "mybatis-phase2-runtime.json").write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    main()
