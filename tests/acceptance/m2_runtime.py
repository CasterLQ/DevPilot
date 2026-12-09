"""Run on the explicitly selected isolated VM checkout. All execution is stub-only."""

import argparse
import hashlib
import json
import secrets
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    if not args.project.startswith("devpilot-m1-"):
        raise ValueError("Choose the isolated M1/M2 project")
    private = ROOT / "deploy/m1/runtime"
    values = json.loads((private / "credentials.json").read_text())
    compose = ["docker", "compose", "-f", "deploy/docker-compose.yml", "-p", args.project]
    results = {}
    tasks = []

    def run(*command, expected=0, **kwargs):
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, timeout=120, **kwargs
        )
        if result.returncode != expected:
            (private / "m2-failed-command.log").write_text(result.stdout + result.stderr)
            raise AssertionError(
                f"Command exited {result.returncode}, expected {expected}; see private log"
            )
        return result.stdout.strip()

    def mark(name):
        results[name] = True
        print("PASS " + name, flush=True)
        (private / "m2-verification.json").write_text(
            json.dumps({"checks": results, "task_ids": tasks}, indent=2) + "\n"
        )

    def sql(query):
        return run(
            "docker",
            "exec",
            args.project + "-mysql-1",
            "sh",
            "-c",
            'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql --user=root --batch --raw --skip-column-names --execute="$1"',
            "sh",
            query,
        )

    def request(path, method="GET", body=None, token=None, key=None, port=38080):
        headers = {
            "Authorization": "Bearer " + (token or values["access_token"]),
            "Content-Type": "application/json",
        }
        if key:
            headers["Idempotency-Key"] = key
        data = (
            json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
        )
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}" + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def submit(goal="M2 fixture", token=None, key=None):
        status, receipt = request(
            "/api/v1/tasks",
            "POST",
            {"project_id": "devpilot", "message": goal},
            token,
            key or str(uuid.uuid4()),
        )
        assert status == 202, (status, receipt)
        tasks.append(receipt["task_id"])
        return receipt

    def wait_for(check, seconds=20):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            value = check()
            if value:
                return value
            time.sleep(0.2)
        raise AssertionError("Timed out waiting for expected state")

    def terminal(receipt):
        def check():
            status, task = request("/api/v1/tasks/" + receipt["task_id"])
            return (
                task
                if status == 200 and task["lifecycle"] in ("SUCCEEDED", "FAILED", "CANCELLED")
                else None
            )

        return wait_for(check)

    def engine(code, input_value=None, expected=0):
        return run(
            "docker",
            "exec",
            "-i",
            args.project + "-agent-engine-1",
            "python",
            "-c",
            code,
            input=json.dumps(input_value) if input_value is not None else "",
            expected=expected,
        )

    def worker(role, fault=None, expected=0):
        command = compose + [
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
        ]
        if fault:
            command += ["--fault", fault]
        return run(*command, expected=expected)

    def native_state(receipt):
        return sql(
            f"SELECT state FROM devpilot_engine.execution_job WHERE execution_id='{receipt['execution_id']}'"
        )

    def published(receipt):
        wait_for(
            lambda: (
                sql(
                    f"SELECT status FROM devpilot_control.outbox_event WHERE task_id='{receipt['task_id']}' AND routing_key='analysis.requested.v1'"
                )
                == "SENT"
            )
        )

    def command(receipt):
        return json.loads(
            bytes.fromhex(
                sql(
                    f"SELECT HEX(payload) FROM devpilot_control.outbox_event WHERE task_id='{receipt['task_id']}' AND routing_key='analysis.requested.v1'"
                )
            )
        )

    def event(receipt, event_type):
        rows = sql(
            f"SELECT HEX(wire) FROM devpilot_engine.engine_event WHERE execution_id='{receipt['execution_id']}' ORDER BY sequence"
        ).splitlines()
        return next(
            value
            for value in (json.loads(bytes.fromhex(row)) for row in rows)
            if value["message_type"] == event_type
        )

    def publish(value, account):
        engine(
            """import sys,json,pika
data=json.load(sys.stdin)
connection=pika.BlockingConnection(pika.ConnectionParameters(host='rabbitmq',virtual_host='devpilot',credentials=pika.PlainCredentials(data['user'],data['password'])))
channel=connection.channel();channel.confirm_delivery()
channel.basic_publish(data['exchange'],data['event']['message_type'],json.dumps(data['event'],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(),pika.BasicProperties(message_id=data['event']['message_id'],delivery_mode=2,content_type='application/json'),mandatory=True)
connection.close()
""",
            {
                "user": "devpilot_" + account,
                "password": values["rabbit_" + account],
                "exchange": "devpilot.commands" if account == "control" else "devpilot.events",
                "event": value,
            },
        )

    def stream(task_id, cursor=None, port=38080):
        headers = {"Authorization": "Bearer " + values["access_token"]}
        if cursor:
            headers["Last-Event-ID"] = cursor
        return urllib.request.urlopen(
            urllib.request.Request(
                f"http://127.0.0.1:{port}/api/v1/tasks/{task_id}/stream", headers=headers
            ),
            timeout=5,
        )

    def read_events(response, amount):
        found = []
        while len(found) < amount:
            raw = response.readline()
            if not raw:
                break
            line = raw.decode().strip()
            if line.startswith("data:"):
                found.append(json.loads(line[5:]))
        return found

    # Characterize repository fencing while its background worker is stopped.
    run(*compose, "stop", "agent-worker")
    run(
        "docker",
        "cp",
        str(ROOT / "devpilot-agent-engine/tests/integration/test_execution_acceptance.py"),
        args.project + "-agent-engine-1:/tmp/m2-repository-test.py",
    )
    run("docker", "exec", args.project + "-agent-engine-1", "python", "/tmp/m2-repository-test.py")
    mark("repository_dedup_and_expired_lease_fencing")
    run(*compose, "up", "-d", "agent-worker")
    success = submit()
    task = terminal(success)
    assert task["task_completed"] and task["event_coverage"] == "complete"
    assert request("/api/v1/tasks/" + success["task_id"] + "/report")[1]["executor_mode"] == "stub"
    insufficient = terminal(submit("[stub:insufficient]"))
    failed = terminal(submit("[stub:fail]"))
    assert (
        insufficient["lifecycle"] == "SUCCEEDED"
        and insufficient["outcome"] == "insufficient_evidence"
        and not insufficient["task_completed"]
    )
    assert failed["lifecycle"] == "FAILED" and not failed["task_completed"]
    mark("real_http_mq_artifact_three_outcomes")

    duplicate = command(success)
    duplicate["message_id"] = "duplicate-" + str(uuid.uuid4())
    publish(duplicate, "control")
    wait_for(
        lambda: (
            sql(
                f"SELECT COUNT(*) FROM devpilot_engine.engine_inbox WHERE message_id='{duplicate['message_id']}'"
            )
            == "1"
        )
    )
    assert (
        sql(
            f"SELECT COUNT(*) FROM devpilot_engine.execution_job WHERE execution_id='{success['execution_id']}'"
        )
        == "1"
    )
    mark("new_message_same_execution_no_second_job")

    run(*compose, "stop", "agent-worker")
    accepted = submit("ACK crash fixture")
    published(accepted)
    worker("consume", "after_ack", 71)
    assert native_state(accepted) == "ACCEPTED"
    commands = compose + [
        "run",
        "--rm",
        "--no-deps",
        "--entrypoint",
        "python",
        "agent-engine",
        "-m",
        "devpilot_engine.worker",
        "--role",
        "execute",
        "--once",
    ]
    with (private / "m2-competing-workers.log").open("w") as log:
        first = subprocess.Popen(commands, cwd=ROOT, stdout=log, stderr=log)
        second = subprocess.Popen(commands, cwd=ROOT, stdout=log, stderr=log)
        assert first.wait(30) == 0 and second.wait(30) == 0
    assert native_state(accepted) == "SUCCEEDED"
    assert (
        sql(
            f"SELECT sequence FROM devpilot_engine.execution_job WHERE execution_id='{accepted['execution_id']}'"
        )
        == "4"
    )
    mark("actual_ack_exit_and_two_competing_workers")

    finished = submit("finish-before-outbox crash")
    published(finished)
    worker("consume")
    worker("execute", "after_finish", 73)
    assert native_state(finished) == "SUCCEEDED"
    worker("publish", "after_confirm", 74)
    sql(
        "UPDATE devpilot_engine.engine_event SET claim_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE status='CLAIMED'"
    )
    worker("publish")
    assert terminal(accepted)["task_completed"] and terminal(finished)["task_completed"]
    mark("actual_finish_exit_confirm_exit_and_outbox_recovery")

    reordered = submit("terminal delivered first")
    published(reordered)
    worker("consume")
    worker("execute")
    final = event(reordered, "execution.finished.v1")
    publish(final, "engine")
    assert terminal(reordered)["task_completed"]
    late = event(reordered, "execution.started.v1")
    late["message_id"] = "late-" + str(uuid.uuid4())
    publish(late, "engine")
    publish(final, "engine")
    time.sleep(1)
    assert terminal(reordered)["lifecycle"] == "SUCCEEDED"
    assert (
        sql(
            f"SELECT COUNT(*) FROM devpilot_control.task_event WHERE task_id='{reordered['task_id']}'"
        )
        == "4"
    )
    assert (
        sql(
            f"SELECT COUNT(*) FROM devpilot_control.analysis_report WHERE execution_id='{reordered['execution_id']}'"
        )
        == "1"
    )
    mark("terminal_first_backfill_late_started_and_duplicate_terminal")

    peer = [
        "docker",
        "compose",
        "-f",
        "deploy/docker-compose.yml",
        "-f",
        "deploy/m2/compose.acceptance.yml",
        "-p",
        args.project,
        "--profile",
        "m2-check",
    ]
    run(*peer, "up", "-d", "--wait", "control-plane-peer")
    with stream(reordered["task_id"]) as response:
        initial = read_events(response, 2)
    with stream(reordered["task_id"], initial[0]["event_id"], 38082) as response:
        replay = read_events(response, 3)
    assert len(initial) == 2 and len(replay) == 3
    assert replay[0]["event_id"] == initial[1]["event_id"]
    try:
        stream(success["task_id"], initial[0]["event_id"])
        raise AssertionError("Foreign cursor was accepted")
    except urllib.error.HTTPError as error:
        assert error.code == 400
    with stream(reordered["task_id"], replay[-1]["event_id"]) as response:
        response.readline()  # Connection has opened and received a heartbeat.
        sql(
            "UPDATE devpilot_control.project_membership SET enabled=false WHERE tenant_id='local' AND project_id='devpilot' AND user_id='operator'"
        )
        try:
            while response.readline():
                pass
        finally:
            sql(
                "UPDATE devpilot_control.project_membership SET enabled=true WHERE tenant_id='local' AND project_id='devpilot' AND user_id='operator'"
            )
    run(*peer, "stop", "control-plane-peer")
    mark("sse_cross_instance_replay_foreign_cursor_and_live_revocation")

    other = "tenant-" + str(uuid.uuid4())
    token = secrets.token_hex(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    sql(
        f"INSERT INTO devpilot_control.tenant VALUES ('{other}',true); INSERT INTO devpilot_control.app_user VALUES ('{other}','operator',true); INSERT INTO devpilot_control.project(tenant_id,project_id) VALUES ('{other}','devpilot'); INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ('{other}','devpilot','operator','ADMIN'); INSERT INTO devpilot_control.access_credential(credential_id,tenant_id,user_id,token_hash) VALUES ('{other}','{other}','operator','{digest}')"
    )
    local = submit(key="shared-m2-key")
    foreign = submit(token=token, key="shared-m2-key")
    assert local["task_id"] != foreign["task_id"]
    assert request("/api/v1/tasks/" + success["task_id"], token=token)[0] == 404
    assert (
        request(
            "/api/v1/tasks",
            "POST",
            {"project_id": "devpilot", "message": "changed"},
            key="shared-m2-key",
        )[0]
        == 409
    )
    forged = dict(final, tenant_id=other, message_id="forged-" + str(uuid.uuid4()))
    publish(forged, "engine")
    time.sleep(1)
    assert (
        sql(
            f"SELECT COUNT(*) FROM devpilot_control.inbox_message WHERE message_id='{forged['message_id']}'"
        )
        == "0"
    )
    mark("tenant_same_ids_independent_keys_and_forged_scope_rejected")

    # Complete the queued tenant fixtures before isolating another crash window.
    run(*compose, "up", "-d", "agent-worker")
    terminal(local)
    wait_for(lambda: native_state(foreign) == "SUCCEEDED")
    run(*compose, "stop", "agent-worker")
    lost = submit("running crash fixture")
    published(lost)
    worker("consume")
    worker("execute", "after_start", 72)
    assert native_state(lost) == "RUNNING"
    sql(
        f"UPDATE devpilot_engine.execution_job SET lease_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE execution_id='{lost['execution_id']}'"
    )
    worker("reap")
    worker("execute")
    worker("publish")
    assert native_state(lost) == "LOST" and terminal(lost)["lifecycle"] == "FAILED"
    mark("running_process_exit_lost_without_model_replay")

    # Actual control-plane process exit after the projection commit, before ACK.
    ack_lost = submit("control ACK crash fixture")
    published(ack_lost)
    worker("consume")
    worker("execute")
    run(*compose, "stop", "control-plane")
    crash_command = compose + [
        "run",
        "--rm",
        "--no-deps",
        "-e",
        "JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=65 -Ddevpilot.test.haltAfterProjection=true",
        "control-plane",
    ]
    with (private / "m2-java-ack-crash.log").open("w") as log:
        crash = subprocess.Popen(crash_command, cwd=ROOT, stdout=log, stderr=log)
        time.sleep(10)
        worker("publish")
        assert crash.wait(40) == 75
    run(*compose, "up", "-d", "--wait", "control-plane")
    assert terminal(ack_lost)["task_completed"]
    assert (
        sql(
            f"SELECT COUNT(*) FROM devpilot_control.task_event WHERE task_id='{ack_lost['task_id']}'"
        )
        == "4"
    )
    mark("actual_java_commit_before_ack_exit_and_redelivery")

    run(*compose, "up", "-d", "agent-worker")
    cancel = submit("[stub:block]")
    wait_for(lambda: native_state(cancel) == "RUNNING")
    assert request("/api/v1/tasks/" + cancel["task_id"] + "/cancel", "POST")[0] == 200
    assert terminal(cancel)["lifecycle"] == "CANCELLED"
    mark("cancel_fences_final_success")
    print(json.dumps({"checks": results, "task_ids": tasks}), flush=True)


if __name__ == "__main__":
    main()
