"""Two focused real-service regressions identified by the independent review."""

import json
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = sys.argv[1]
if not PROJECT.startswith("devpilot-m1-"):
    raise ValueError("Choose the isolated M1/M2 project")
COMPOSE = ["docker", "compose", "-f", "deploy/docker-compose.yml", "-p", PROJECT]
PRIVATE = ROOT / "deploy/m1/runtime"
TOKEN = json.loads((PRIVATE / "credentials.json").read_text())["access_token"]


def run(*args):
    return subprocess.run(
        args, cwd=ROOT, check=True, capture_output=True, text=True, timeout=90
    ).stdout.strip()


def sql(query):
    return run(
        "docker",
        "exec",
        PROJECT + "-mysql-1",
        "sh",
        "-c",
        'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql -uroot -N --raw -e "$1"',
        "sh",
        query,
    )


def request(path, body=None):
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "Content-Type": "application/json",
        "Idempotency-Key": str(uuid.uuid4()),
    }
    req = urllib.request.Request(
        "http://127.0.0.1:38080" + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read())


def wait(check, seconds=12):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        value = check()
        if value:
            return value
        time.sleep(0.2)
    return None


def worker(role):
    run(
        *COMPOSE,
        "run",
        "--rm",
        "--no-deps",
        "--entrypoint",
        "python",
        "agent-engine",
        "-m",
        "devpilot_engine.worker",
        "--role",
        role,
        "--once",
    )


def prepare():
    receipt = request(
        "/api/v1/tasks", {"project_id": "devpilot", "message": "M2 projection review fixture"}
    )
    assert wait(
        lambda: (
            sql(
                f"SELECT status FROM devpilot_control.outbox_event WHERE task_id='{receipt['task_id']}'"
            )
            == "SENT"
        )
    )
    worker("consume")
    worker("execute")
    return receipt


def main():
    run(*COMPOSE, "stop", "agent-worker")
    results = {}
    try:
        cancelled = prepare()
        request("/api/v1/tasks/" + cancelled["task_id"] + "/cancel", {})
        worker("publish")
        assert wait(
            lambda: request("/api/v1/tasks/" + cancelled["task_id"])["lifecycle"] == "CANCELLED"
        )
        visible = json.loads(
            bytes.fromhex(
                sql(
                    f"SELECT HEX(CAST(payload AS CHAR)) FROM devpilot_control.task_event WHERE task_id='{cancelled['task_id']}' ORDER BY task_sequence DESC LIMIT 1"
                )
            )
        )["event"]
        results["cancelled_terminal_sse_matches_query"] = (
            visible["message_type"] == "execution.cancelled.v1"
            and visible["payload"]["task_completed"] is False
            and "report_ref" not in visible["payload"]
        )
        gap = prepare()
        execution = gap["execution_id"]
        first = sql(
            f"SELECT HEX(wire) FROM devpilot_engine.engine_event WHERE execution_id='{execution}' AND sequence=1"
        )
        first_event = json.loads(bytes.fromhex(first))
        sql(
            f"DELETE FROM devpilot_engine.engine_event WHERE execution_id='{execution}' AND sequence=1"
        )
        try:
            worker("publish")
            assert wait(
                lambda: request("/api/v1/tasks/" + gap["task_id"])["lifecycle"] == "SUCCEEDED"
            )
            assert request("/api/v1/tasks/" + gap["task_id"])["event_coverage"] == "gap"
        finally:
            sql(
                f"INSERT INTO devpilot_engine.engine_event(message_id,execution_id,sequence,wire) VALUES ('{first_event['message_id']}','{execution}',1,X'{first}')"
            )
        results["single_remaining_gap_repairs_after_history_restored"] = bool(
            wait(lambda: request("/api/v1/tasks/" + gap["task_id"])["event_coverage"] == "complete")
        )
    finally:
        run(*COMPOSE, "up", "-d", "agent-worker")
    (PRIVATE / "m2-review-regressions.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results))
    assert all(results.values()), results


if __name__ == "__main__":
    main()
