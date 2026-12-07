"""Live VM acceptance for Phase 3: SSE output_delta streaming, tiered model routing, and MySQL checkpoint resume."""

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


def read_sse_events(
    url: str,
    headers: dict,
    *,
    last_event_id: str | None = None,
    stop_on_terminal: bool = True,
    timeout: float = 40.0,
) -> list[dict]:
    """Stream SSE frames from control-plane until terminal event or stream close."""
    req_headers = {"Accept": "text/event-stream", **headers}
    if last_event_id:
        req_headers["Last-Event-ID"] = last_event_id
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    frames: list[dict] = []
    deadline = time.time() + timeout
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ev_id = ""
        ev_name = ""
        data_lines: list[str] = []
        while time.time() < deadline:
            raw_line = resp.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if line.startswith(":"):
                continue
            if line == "":
                if data_lines:
                    parsed = json.loads("\n".join(data_lines))
                    frames.append({"id": ev_id, "event": ev_name, "body": parsed})
                    msg_type = parsed.get("event", {}).get("message_type", "")
                    if stop_on_terminal and msg_type in {
                        "execution.finished.v1",
                        "execution.failed.v1",
                        "execution.cancelled.v1",
                        "execution.lost.v1",
                    }:
                        break
                ev_id = ""
                ev_name = ""
                data_lines = []
                continue
            if line.startswith("id:"):
                ev_id = line[3:].strip()
            elif line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip(" "))
    return frames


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
    project_id = f"phase3-{suffix}"
    session_id = f"sess-phase3-{suffix}"
    scope_digest = hashlib.sha256(
        json.dumps([tenant_id, project_id], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    evidence: dict = {"project_id": project_id, "checks": {}}
    try:
        # 0. Verify schema migration 6 (m7_step_checkpoint) is active in devpilot_engine
        schema_ver = docker_mysql(
            args.project, "SELECT MAX(version) FROM devpilot_engine.engine_schema_version;"
        )
        assert int(schema_ver) >= 6, f"Expected schema version >= 6, got {schema_ver}"
        evidence["checks"]["schema_version"] = int(schema_ver)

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

p = pathlib.Path('/tmp/phase3_seed.md')
p.write_text(
    '# Runtime Architecture Guidelines\\n\\n'
    '## Streaming\\nCoalesce model token deltas before persisting SSE events to avoid per-token database amplification.\\n\\n'
    '## Resilience\\nUse exponential backoff with Retry-After on HTTP 429 and automatic fallback models on 503 exhaustion.\\n\\n'
    '## Checkpoints\\nPersist step checkpoints after Planner and EvidenceMerged so retries resume without repeating completed work.\\n',
    encoding='utf-8',
)
res = provision('{tenant_id}', '{project_id}', 1, p)
ws = pathlib.Path('/var/lib/devpilot') / digest(['{tenant_id}', '{project_id}']) / 'workspace'
(ws / 'gateway.py').write_text(
    'def route_model(role: str) -> str:\\n'
    '    return "fast" if role == "Planner" else "reasoning"\\n',
    encoding='utf-8',
)
(ws / 'repo.json').write_text(json.dumps({{
    'mode': 'mock',
    'commits': [{{'sha': 'b' * 40, 'message': 'Add tiered model router', 'source': 'mock:commit:1'}}],
    'issues': [{{
        'id': 77,
        'title': 'Verify streaming coalescing and checkpoint recovery',
        'body': 'Ensure output_delta streams cleanly and step checkpoints avoid duplicate tool work.',
        'state': 'open',
        'severity': 2,
        'source': 'mock:issue:77',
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

        # 1. Submit initial repo_analysis task and consume live SSE stream
        goal = "检查仓库问题并总结流式输出与检查点恢复架构"
        status_code, created_a = http_json(
            f"{args.control_url}/api/v1/tasks",
            method="POST",
            headers={**headers, "Idempotency-Key": f"phase3-a-{suffix}"},
            body={"project_id": project_id, "message": goal},
        )
        assert status_code in (200, 201, 202), (status_code, created_a)
        task_a_id = created_a["task_id"]
        exec_a_id = created_a["execution_id"]
        session_id = created_a["session_id"]

        frames_a = read_sse_events(
            f"{args.control_url}/api/v1/tasks/{task_a_id}/stream",
            headers,
            stop_on_terminal=True,
            timeout=60.0,
        )
        delta_frames = [
            f for f in frames_a if f["body"]["event"]["message_type"] == "execution.output_delta.v1"
        ]
        assert len(delta_frames) >= 1, f"Expected output_delta SSE frames, got {[f['body']['event']['message_type'] for f in frames_a]}"
        chunk_indices = [f["body"]["event"]["payload"]["chunk_index"] for f in delta_frames]
        assert chunk_indices == list(range(len(delta_frames))), chunk_indices
        assert delta_frames[-1]["body"]["event"]["payload"]["is_final"] is True, delta_frames[-1]
        assembled_stream = "".join(f["body"]["event"]["payload"]["delta"] for f in delta_frames)
        assert assembled_stream.strip(), "Assembled streamed output is empty"

        # 2. Verify Last-Event-ID incremental replay returns strictly later frames without duplicates
        cursor_id = delta_frames[0]["id"]
        cursor_seq = delta_frames[0]["body"]["task_sequence"]
        replay_frames = read_sse_events(
            f"{args.control_url}/api/v1/tasks/{task_a_id}/stream",
            headers,
            last_event_id=cursor_id,
            stop_on_terminal=True,
            timeout=15.0,
        )
        assert replay_frames, "Expected replay frames after Last-Event-ID"
        assert all(f["body"]["task_sequence"] > cursor_seq for f in replay_frames), replay_frames
        assert all(f["id"] != cursor_id for f in replay_frames), replay_frames

        task_a = wait_task(args.control_url, headers, task_a_id)
        assert task_a["lifecycle"] == "SUCCEEDED", task_a
        _, report_a = http_json(f"{args.control_url}/api/v1/tasks/{task_a_id}/report", headers=headers)
        assert report_a["outcome"] == "completed" and report_a["task_completed"] is True, report_a
        routing_a = report_a.get("model_routing") or {}
        assert routing_a.get("total_calls", 0) >= 3, routing_a
        assert "fast" in (routing_a.get("tiers") or {}), routing_a
        assert "reasoning" in (routing_a.get("tiers") or {}), routing_a
        assert report_a.get("checkpoint_recovery", {}).get("resumed") is False, report_a

        cp_rows = docker_mysql(
            args.project,
            f"SELECT step_name, step_order FROM devpilot_engine.m7_step_checkpoint WHERE execution_id='{exec_a_id}' ORDER BY step_order;",
        )
        assert "Planner" in cp_rows and "EvidenceMerged" in cp_rows, cp_rows

        evidence["checks"]["streaming_and_routing"] = {
            "task_id": task_a_id,
            "delta_chunks": len(delta_frames),
            "streamed_chars": len(assembled_stream),
            "replay_frames_after_cursor": len(replay_frames),
            "model_routing_tiers": routing_a.get("tiers"),
            "avg_ttft_ms": routing_a.get("avg_ttft_ms"),
            "admitted_model_calls": report_a.get("admitted_model_calls"),
            "checkpoints_saved": cp_rows.splitlines(),
        }

        # 3. Simulate worker crash on exec_a (mark execution_job FAILED) and submit retry task_b
        #    in the same session/goal/config/knowledge -> must resume from EvidenceMerged!
        docker_mysql(
            args.project,
            f"UPDATE devpilot_engine.execution_job SET state='FAILED' WHERE execution_id='{exec_a_id}';",
        )
        status_code, created_b = http_json(
            f"{args.control_url}/api/v1/tasks",
            method="POST",
            headers={**headers, "Idempotency-Key": f"phase3-b-{suffix}"},
            body={"project_id": project_id, "session_id": session_id, "message": goal},
        )
        assert status_code in (200, 201, 202), (status_code, created_b)
        task_b_id = created_b["task_id"]
        frames_b = read_sse_events(
            f"{args.control_url}/api/v1/tasks/{task_b_id}/stream",
            headers,
            stop_on_terminal=True,
            timeout=60.0,
        )
        task_b = wait_task(args.control_url, headers, task_b_id)
        assert task_b["lifecycle"] == "SUCCEEDED", task_b
        _, report_b = http_json(f"{args.control_url}/api/v1/tasks/{task_b_id}/report", headers=headers)
        assert report_b["outcome"] == "completed" and report_b["task_completed"] is True, report_b
        recovery = report_b.get("checkpoint_recovery") or {}
        assert recovery.get("resumed") is True, recovery
        assert recovery.get("source_execution_id") == exec_a_id, recovery
        assert recovery.get("from_step") == "EvidenceMerged", recovery
        assert "Planner" in (recovery.get("skipped_steps") or []), recovery
        assert "Research" in (recovery.get("skipped_steps") or []), recovery
        assert "Developer" in (recovery.get("skipped_steps") or []), recovery
        assert report_b["admitted_model_calls"] < report_a["admitted_model_calls"], (
            report_b["admitted_model_calls"],
            report_a["admitted_model_calls"],
        )
        cp_stage_events = [
            f
            for f in frames_b
            if f["body"]["event"]["message_type"] == "execution.stage_changed.v1"
            and f["body"]["event"]["payload"].get("stage") == "Checkpoint"
        ]
        assert len(cp_stage_events) == 1, cp_stage_events
        delta_frames_b = [
            f for f in frames_b if f["body"]["event"]["message_type"] == "execution.output_delta.v1"
        ]
        assert len(delta_frames_b) >= 1 and delta_frames_b[-1]["body"]["event"]["payload"]["is_final"] is True

        evidence["checks"]["checkpoint_resume"] = {
            "resumed_task_id": task_b_id,
            "source_execution_id": recovery.get("source_execution_id"),
            "from_step": recovery.get("from_step"),
            "skipped_steps": recovery.get("skipped_steps"),
            "calls_before_resume": report_a.get("admitted_model_calls"),
            "calls_after_resume": report_b.get("admitted_model_calls"),
            "delta_chunks": len(delta_frames_b),
        }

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
