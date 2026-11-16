"""Compact real Agno/MySQL/MCP/retrieval acceptance on the isolated VM."""

import argparse
import json
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    assert args.project.startswith("devpilot-m1-")
    private = ROOT / "deploy/m1/runtime"
    secret = json.loads((private / "credentials.json").read_text())
    compose = ["docker", "compose", "-f", "deploy/docker-compose.yml", "-p", args.project]
    checks = {}
    ids = []

    def run(*command, expected=0, **kw):
        result = subprocess.run(
            command, cwd=ROOT, text=True, capture_output=True, timeout=120, **kw
        )
        if result.returncode != expected:
            (private / "m3-failed-command.log").write_text(result.stdout + result.stderr)
            raise AssertionError(f"Command exit {result.returncode}, expected {expected}")
        return result.stdout.strip()

    def sql(query):
        return run(
            "docker",
            "exec",
            args.project + "-mysql-1",
            "sh",
            "-c",
            'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql -uroot -N --raw -e "$1"',
            "sh",
            query,
        )

    def api(path, body=None):
        req = urllib.request.Request(
            "http://127.0.0.1:38080" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": "Bearer " + secret["access_token"],
                "Content-Type": "application/json",
                "Idempotency-Key": str(uuid.uuid4()),
            },
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.loads(response.read())

    def wait(check, seconds=90):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            value = check()
            if value:
                return value
            time.sleep(0.3)
        raise AssertionError("M3 state timeout")

    def submit(goal):
        receipt = api("/api/v1/tasks", {"project_id": "devpilot", "message": goal})
        ids.append(receipt["execution_id"])
        return receipt

    def terminal(receipt):
        task = wait(
            lambda: (
                value
                if (value := api("/api/v1/tasks/" + receipt["task_id"]))["lifecycle"]
                in ("SUCCEEDED", "FAILED", "CANCELLED")
                else None
            )
        )
        assert task["lifecycle"] == "SUCCEEDED", task
        return api("/api/v1/tasks/" + receipt["task_id"] + "/report")

    def mark(name):
        checks[name] = True
        print("PASS " + name, flush=True)
        (private / "m3-verification.json").write_text(
            json.dumps({"checks": checks, "execution_ids": ids}, indent=2) + "\n"
        )

    knowledge = terminal(submit("根据项目知识文档概括DevPilot定位和核心架构"))
    assert (
        knowledge["executor_mode"] == "agno"
        and knowledge["model_provider"] == "mock"
        and knowledge["route"] == "knowledge_only"
    )
    repo = terminal(submit("结合项目文档分析最近提交和未解决Issue"))
    assert (
        repo["route"] == "repo_analysis"
        and repo["repository_mode"] == "mock"
        and "Developer" in repo["trace"]
    )
    assert "get_project_summary" in repo["tools"]
    memory = terminal(submit("记住报告使用Markdown"))
    assert memory["route"] == "memory_only"
    assert (
        sql(
            f"SELECT application_committed FROM devpilot_engine.m3_native_binding WHERE execution_id='{memory['execution_id']}'"
        )
        == "1"
    )
    mark("native_agno_router_parallel_loop_readonly_mcp_and_memory_commit")
    run(*compose, "stop", "-t", "1", "agent-worker", "agent-publisher")
    probe = submit("M3 scoped context validation")
    wait(
        lambda: (
            sql(
                f"SELECT state FROM devpilot_engine.execution_job WHERE execution_id='{probe['execution_id']}'"
            )
            == "ACCEPTED"
        )
    )
    raw = run(
        *compose,
        "run",
        "--rm",
        "--no-deps",
        "--entrypoint",
        "python",
        "-v",
        str(ROOT / "tests/acceptance/m3_storage_probe.py") + ":/tmp/m3-storage-probe.py:ro",
        "agent-worker",
        "/tmp/m3-storage-probe.py",
        probe["execution_id"],
    )
    result = json.loads(raw.splitlines()[-1])
    mark("native_memory_scope_snapshot_update_delete_revocation_and_call_cap")
    code = """import os,json,sys,pika
event=json.load(sys.stdin);c=pika.BlockingConnection(pika.ConnectionParameters(host='rabbitmq',virtual_host='devpilot',credentials=pika.PlainCredentials(os.environ['DEVPILOT_RABBIT_USER'],os.environ['DEVPILOT_RABBIT_PASSWORD'])));ch=c.channel();ch.confirm_delivery();ch.basic_publish('devpilot.events',event['message_type'],json.dumps(event).encode(),pika.BasicProperties(message_id=event['message_id'],delivery_mode=2),mandatory=True);c.close()
"""
    run(
        "docker",
        "exec",
        "-i",
        args.project + "-agent-engine-1",
        "python",
        "-c",
        code,
        input=json.dumps(result["last_event"]),
    )
    wait(
        lambda: (
            sql(
                f"SELECT COUNT(*) FROM devpilot_control.execution_event WHERE execution_id='{probe['execution_id']}'"
            )
            == "117"
        )
    )
    mark("history_gap_backfill_crosses_100_event_page")
    sql(
        f"UPDATE devpilot_engine.execution_job SET lease_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE execution_id='{probe['execution_id']}'"
    )
    wait(
        lambda: (
            sql(
                f"SELECT state FROM devpilot_engine.execution_job WHERE execution_id='{probe['execution_id']}'"
            )
            == "LOST"
        )
    )
    assert (
        sql(
            f"SELECT COUNT(*) FROM devpilot_engine.m3_memory_stage WHERE execution_id='{probe['execution_id']}'"
        )
        == "0"
    )
    mark("expired_lease_discards_staged_memory")
    run(*compose, "start", "agent-publisher")
    orphan = submit("根据知识库简述DevPilot架构")
    wait(
        lambda: (
            sql(
                f"SELECT state FROM devpilot_engine.execution_job WHERE execution_id='{orphan['execution_id']}'"
            )
            == "ACCEPTED"
        )
    )
    run(
        *compose,
        "run",
        "--rm",
        "--no-deps",
        "--entrypoint",
        "python",
        "agent-worker",
        "-m",
        "devpilot_engine.worker",
        "--role",
        "execute",
        "--once",
        "--fault",
        "after_native",
        expected=76,
    )
    assert (
        sql(
            f"SELECT verified FROM devpilot_engine.m3_native_binding WHERE execution_id='{orphan['execution_id']}'"
        )
        == "1"
    )
    wait(lambda: api("/api/v1/tasks/" + orphan["task_id"])["lifecycle"] == "RUNNING")
    count = sql(
        f"SELECT COUNT(*) FROM devpilot_engine.m3_model_call WHERE execution_id='{orphan['execution_id']}'"
    )
    sql(
        f"UPDATE devpilot_engine.execution_job SET lease_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE execution_id='{orphan['execution_id']}'"
    )
    wait(
        lambda: (
            sql(
                f"SELECT reconciliation_state FROM devpilot_engine.m3_native_binding WHERE execution_id='{orphan['execution_id']}'"
            )
            == "NATIVE_ONLY"
        )
    )
    assert (
        sql(
            f"SELECT COUNT(*) FROM devpilot_engine.m3_model_call WHERE execution_id='{orphan['execution_id']}'"
        )
        == count
    )
    mark("native_run_before_application_exit_reconciles_without_model_replay")
    run(*compose, "start", "agent-worker")
    print(json.dumps({"checks": checks, "execution_ids": ids}), flush=True)


if __name__ == "__main__":
    main()
