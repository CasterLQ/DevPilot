"""Live VM acceptance for Phase 4: OpenInference OTel trace spans in reports and in-container EvalOps suite."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


def docker_mysql(project: str, sql: str) -> str:
    proc = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            f"{project}-mysql-1",
            "sh",
            "-c",
            "MYSQL_PWD=$(cat /run/secrets/mysql_root_password) exec mysql -uroot -N -B",
        ],
        input=sql,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def http_json(url: str, method: str = "GET", headers: dict | None = None, body: dict | None = None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/json", **(headers or {})}
    if data is not None:
        req_headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {err.code} {method} {url}: {raw}") from err


def wait_task(base: str, headers: dict, task_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, task = http_json(f"{base}/api/v1/tasks/{task_id}", headers=headers)
        if task.get("lifecycle") in {"SUCCEEDED", "FAILED", "CANCELLED"}:
            return task
        time.sleep(1.0)
    raise TimeoutError(f"Task {task_id} did not reach terminal state within {timeout}s")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="devpilot-m1-20261116")
    parser.add_argument("--control-url", default="http://127.0.0.1:38080")
    args = parser.parse_args()

    creds = json.loads(Path("deploy/m1/runtime/credentials.json").read_text(encoding="utf-8"))
    headers = {"Authorization": f"Bearer {creds['access_token']}"}
    tenant_id = "local"
    suffix = uuid.uuid4().hex[:8]
    project_id = f"phase4-{suffix}"
    scope_digest = hashlib.sha256(
        json.dumps([tenant_id, project_id], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    evidence: dict = {"project_id": project_id, "checks": {}}
    try:
        docker_mysql(
            args.project,
            f"""
            INSERT INTO devpilot_control.project (tenant_id, project_id, config_version, knowledge_version)
            VALUES ('{tenant_id}', '{project_id}', 1, 'index-init-{suffix}');
            INSERT INTO devpilot_control.project_membership (tenant_id, project_id, user_id, role)
            VALUES ('{tenant_id}', '{project_id}', 'operator', 'ADMIN');
            """,
        )

        seed_code = f"""
import json, pathlib
from devpilot_engine.runtime.resources import provision
from devpilot_engine.analysis.scope import digest

p = pathlib.Path('/tmp/phase4_seed.md')
p.write_text('# Observability Guidelines\\nEmit OpenInference spans for agents, tools, retrievers, and guardrails.\\n', encoding='utf-8')
res = provision('{tenant_id}', '{project_id}', 1, p)
ws = pathlib.Path('/var/lib/devpilot') / digest(['{tenant_id}', '{project_id}']) / 'workspace'
(ws / 'tracer_demo.py').write_text('def emit_span():\\n    return "ok"\\n', encoding='utf-8')
(ws / 'repo.json').write_text(json.dumps({{
    'mode': 'mock',
    'commits': [{{'sha': 'c' * 40, 'message': 'Wire OpenInference tracing', 'source': 'mock:commit:1'}}],
    'issues': [{{
        'id': 88,
        'title': 'Audit OTel span hierarchy in tracer_demo.py',
        'body': 'Verify CHAIN, AGENT, TOOL, RETRIEVER, and GUARDRAIL span kinds.',
        'state': 'open',
        'severity': 1,
        'source': 'mock:issue:88',
    }}],
}}), encoding='utf-8')
print(json.dumps(res))
"""
        proc = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                "deploy/docker-compose.yml",
                "-f",
                "deploy/docker-compose.milvus.yml",
                "-p",
                args.project,
                "exec",
                "-T",
                "resource-worker",
                "python",
                "-c",
                seed_code,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        seeded = json.loads(proc.stdout.strip().splitlines()[-1])
        docker_mysql(
            args.project,
            f"UPDATE devpilot_control.project SET knowledge_version='{seeded['knowledge_version']}' WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';",
        )

        # 1. Verify live task report contains structured OpenInference OTel trace spans
        st, receipt = http_json(
            f"{args.control_url}/api/v1/tasks",
            method="POST",
            headers={**headers, "Idempotency-Key": f"phase4-trace-{suffix}"},
            body={
                "project_id": project_id,
                "message": "检查仓库源码 tracer_demo.py 和 Issue，并总结可观测性规范。",
            },
        )
        assert st == 202, receipt
        task = wait_task(args.control_url, headers, receipt["task_id"])
        assert task["lifecycle"] == "SUCCEEDED" and task["task_completed"] is True, task
        _, report = http_json(f"{args.control_url}/api/v1/tasks/{receipt['task_id']}/report", headers=headers)
        trace = report.get("observability_trace") or {}
        assert len(trace.get("otel_trace_id", "")) == 32, trace
        assert trace.get("span_count", 0) >= 8, trace
        kinds = trace.get("span_kinds") or {}
        for expected_kind in ("CHAIN", "AGENT", "TOOL", "RETRIEVER", "GUARDRAIL"):
            assert kinds.get(expected_kind, 0) >= 1, (expected_kind, kinds)

        evidence["checks"]["live_otel_trace"] = {
            "task_id": receipt["task_id"],
            "otel_trace_id": trace["otel_trace_id"],
            "exporter": trace.get("exporter"),
            "span_count": trace["span_count"],
            "span_kinds": kinds,
            "total_duration_ms": trace.get("total_duration_ms"),
        }

        # 2. Run the bundled 12-case EvalOps suite inside the live agent-worker container with regression gate
        eval_cmd = (
            "from pathlib import Path; import json; "
            "from devpilot_engine.evals.runner import default_dataset_path, main; "
            "baseline = default_dataset_path().with_name('devpilot_eval_v1_baseline.json'); "
            "out = Path('/tmp/phase4_eval_vm.json'); "
            "rc = main(['--provider', 'mock', '--output', str(out), '--baseline', str(baseline), '--fail-on-regression']); "
            "assert rc == 0, rc; "
            "data = json.loads(out.read_text(encoding='utf-8')); "
            "print('EVAL_JSON:' + json.dumps({k: data[k] for k in ('dataset_version', 'evaluation_mode', 'quality_status', 'total_cases', 'passed_cases', 'metrics')}, ensure_ascii=False))"
        )
        eval_proc = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                "deploy/docker-compose.yml",
                "-f",
                "deploy/docker-compose.milvus.yml",
                "-p",
                args.project,
                "exec",
                "-T",
                "agent-worker",
                "python",
                "-c",
                eval_cmd,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        eval_line = next(
            line[len("EVAL_JSON:") :]
            for line in eval_proc.stdout.splitlines()
            if line.startswith("EVAL_JSON:")
        )
        eval_summary = json.loads(eval_line)
        assert eval_summary["passed_cases"] == 12 and eval_summary["total_cases"] == 12, eval_summary
        assert eval_summary["evaluation_mode"] == "offline_mock_harness", eval_summary
        assert eval_summary["quality_status"] == "harness_verified_only", eval_summary
        evidence["checks"]["in_container_evalops"] = eval_summary

        print(json.dumps({"status": "PASS", **evidence}, ensure_ascii=False, indent=2))
    finally:
        try:
            docker_mysql(
                args.project,
                f"""
                DELETE FROM devpilot_engine.m7_step_checkpoint WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.task_event WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.project_membership WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.project WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                """,
            )
            subprocess.run(
                [
                    "docker",
                    "compose",
                    "-f",
                    "deploy/docker-compose.yml",
                    "-f",
                    "deploy/docker-compose.milvus.yml",
                    "-p",
                    args.project,
                    "exec",
                    "-T",
                    "resource-worker",
                    "python",
                    "-c",
                    (
                        "import shutil, pathlib; "
                        f"shutil.rmtree(pathlib.Path('/var/lib/devpilot/{scope_digest}'), ignore_errors=True)"
                    ),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
        except Exception:
            pass


if __name__ == "__main__":
    main()
