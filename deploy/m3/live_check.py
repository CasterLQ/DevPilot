"""One explicitly authorized read-only model task with a persisted eight-call ceiling."""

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

    def run(*cmd):
        return subprocess.run(
            cmd, cwd=ROOT, check=True, capture_output=True, text=True, timeout=420
        )

    run(*compose, "stop", "-t", "1", "agent-worker")
    receipt = None
    try:
        body = {
            "project_id": "devpilot",
            "message": "只根据项目知识文档，用中文简述DevPilot的定位和核心架构。明确说明未知项。",
        }
        request = urllib.request.Request(
            "http://127.0.0.1:38080/api/v1/tasks",
            data=json.dumps(body).encode(),
            headers={
                "Authorization": "Bearer " + secret["access_token"],
                "Content-Type": "application/json",
                "Idempotency-Key": "m3-authorized-live-" + str(uuid.uuid4()),
            },
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            receipt = json.loads(response.read())
        (private / "m3-live-task.json").write_text(json.dumps(receipt, indent=2) + "\n")
        time.sleep(2)
        command = [
            "docker",
            "run",
            "--rm",
            "--network",
            args.project + "_default",
            "--env-file",
            str(private / "engine.env"),
            "--env-file",
            str(private / "live-model.env"),
            "--memory",
            "2560m",
            "--cpus",
            "2",
            "--entrypoint",
            "python",
            "-v",
            args.project + "_m3_resources:/var/lib/devpilot:ro",
            "-v",
            str(ROOT / "deploy/m3/model-cache") + ":/models:ro",
            "devpilot-agent-engine:m3",
            "-m",
            "devpilot_engine.worker",
            "--role",
            "execute",
            "--once",
        ]
        result = run(*command)
        (private / "m3-live-worker.log").write_text(result.stdout + result.stderr)
        for _ in range(45):
            request = urllib.request.Request(
                "http://127.0.0.1:38080/api/v1/tasks/" + receipt["task_id"],
                headers={"Authorization": "Bearer " + secret["access_token"]},
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                task = json.loads(response.read())
            if task["lifecycle"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
                break
            time.sleep(1)
        sql = (
            "SELECT JSON_OBJECT('calls',COUNT(*),'returned',SUM(status='RETURNED'),"
            "'reported_call_count',SUM(JSON_TYPE(JSON_EXTRACT(usage_json,'$.total_tokens'))='INTEGER'),"
            "'missing_usage_count',SUM(COALESCE(JSON_TYPE(JSON_EXTRACT(usage_json,'$.total_tokens')),'NULL')<>'INTEGER'),"
            "'input_tokens',SUM(CASE WHEN JSON_TYPE(JSON_EXTRACT(usage_json,'$.input_tokens'))='INTEGER' THEN CAST(JSON_EXTRACT(usage_json,'$.input_tokens') AS UNSIGNED) END),"
            "'output_tokens',SUM(CASE WHEN JSON_TYPE(JSON_EXTRACT(usage_json,'$.output_tokens'))='INTEGER' THEN CAST(JSON_EXTRACT(usage_json,'$.output_tokens') AS UNSIGNED) END)) FROM devpilot_engine.m3_model_call WHERE execution_id='"
            + receipt["execution_id"]
            + "' AND provider<>'mock'"
        )
        usage = json.loads(
            run(
                "docker",
                "exec",
                args.project + "-mysql-1",
                "sh",
                "-c",
                'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql -uroot -N --raw -e "$1"',
                "sh",
                sql,
            ).stdout
        )
        record = {"task": task, "usage": usage, "limit": 8, "read_only": True}
        (private / "m3-live-verification.json").write_text(json.dumps(record, indent=2) + "\n")
        print(json.dumps(record), flush=True)
        assert 0 < usage["calls"] <= 8
        assert task["lifecycle"] == "SUCCEEDED", record
    finally:
        run(*compose, "start", "agent-worker")


if __name__ == "__main__":
    main()
