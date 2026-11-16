"""Bounded integration check for an explicitly selected isolated Compose project."""

import argparse
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(*args):
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    if not args.project.startswith("devpilot-m1-"):
        raise ValueError("Choose an isolated devpilot-m1- project")
    compose = [
        "docker",
        "compose",
        "-f",
        "deploy/docker-compose.yml",
        "-f",
        "deploy/m1/compose.integration.yml",
        "-p",
        args.project,
    ]
    secret = json.loads((ROOT / "deploy/m1/runtime/credentials.json").read_text())
    evidence = {"project": args.project, "checks": {}}
    path = ROOT / "deploy/m1/runtime/verification.json"

    def request(port, endpoint, method="GET", value=None, token=None, key=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        body = json.dumps(value).encode() if value is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{endpoint}", data=body, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def sql(query):
        return run(
            "docker",
            "exec",
            f"{args.project}-mysql-1",
            "sh",
            "-c",
            'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql --user=root --batch --skip-column-names --execute="$1"',
            "sh",
            query,
        )

    own_ids = set(
        run(
            "docker",
            "ps",
            "--filter",
            "label=com.docker.compose.project=" + args.project,
            "--format",
            "{{.ID}}",
        ).splitlines()
    )
    original_ids = [
        value
        for value in run("docker", "ps", "--format", "{{.ID}}").splitlines()
        if value not in own_ids
    ]
    # The temporary provisioning process reads the private mount as container root.
    run(
        *compose,
        "run",
        "--rm",
        "--no-deps",
        "--user",
        "0:0",
        "--entrypoint",
        "python",
        "-v",
        str(ROOT / "deploy/m1/runtime/credentials.json") + ":/run/devpilot/credentials.json:ro",
        "agent-engine",
        "-m",
        "devpilot_engine.provision",
    )
    status, _ = request(38081, "/internal/v1/identity")
    assert status == 401
    assert request(38081, "/internal/v1/identity", token=secret["access_token"])[0] == 401
    assert request(38081, "/internal/v1/identity", token=secret["internal_token"])[0] == 200
    evidence["checks"]["engine_service_identity"] = True

    key = "restart-" + str(uuid.uuid4())
    body = {"project_id": "devpilot", "message": "M1 restart durability fixture"}
    status, receipt = request(38080, "/api/v1/tasks", "POST", body, secret["access_token"], key)
    assert status == 202, (status, receipt)
    task_id = receipt["task_id"]
    assert (
        sql(f"SELECT status FROM devpilot_control.outbox_event WHERE task_id='{task_id}'")
        == "PENDING"
    )
    evidence["checks"]["committed_before_publisher_start"] = True
    run(*compose, "stop", "redis")
    try:
        assert request(38080, "/actuator/health/liveness")[0] == 200
        assert request(38080, "/actuator/health/readiness")[0] == 503
        assert request(38080, "/api/v1/tasks", "POST", body, secret["access_token"], key)[0] == 503
        evidence["checks"]["redis_failure_closes_auth_readiness_not_liveness"] = True
    finally:
        run(*compose, "start", "redis")

    # Recreate every service, retaining the explicitly named project's volumes.
    run(*compose, "down", "--timeout", "15")
    run(*compose, "up", "-d", "--wait", "--wait-timeout", "150")
    for _ in range(30):
        if (
            sql(f"SELECT status FROM devpilot_control.outbox_event WHERE task_id='{task_id}'")
            == "SENT"
        ):
            break
        time.sleep(1)
    else:
        raise AssertionError("Pending Outbox did not publish after restart")
    status, replay = request(38080, "/api/v1/tasks", "POST", body, secret["access_token"], key)
    assert status == 202 and replay == receipt
    evidence["checks"]["restart_preserves_task_receipt_and_publishes_outbox"] = True
    assert request(38080, "/actuator/health/readiness")[0] == 200
    assert request(38081, "/health/ready")[0] == 200
    evidence["checks"]["both_services_ready_after_recreation"] = True
    for container in original_ids:
        assert run("docker", "inspect", "--format", "{{.State.Running}}", container) == "true"
    evidence["original_running_containers"] = len(original_ids)
    evidence["checks"]["original_container_ids_still_running"] = True
    evidence["task_id"] = task_id
    path.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence))


if __name__ == "__main__":
    main()
