"""Stepped load benchmark for DevPilot live container stack (offline mock model, zero LLM API cost).

Tests three production paths against real Java Control Plane + MySQL + Redis + RabbitMQ + Milvus v3 + Python Agent Engine:
  1. Task ingestion stepped concurrency (10 -> 25 -> 40) + 20-way Idempotency-Key storm + full async drain integrity.
  2. Live SSE event delivery latency via Redis Pub/Sub + 64-stream saturation & 429 STREAM_LIMIT overload protection.
  3. Milvus v3 + Okapi BM25 hybrid RAG stepped read load (5 -> 10 -> 20 concurrency, 15s each) + docker stats snapshots.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import http.client
import json
import math
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil(len(ordered) * (pct / 100.0))) - 1))
    return round(ordered[idx], 2)


def summarize_latencies(latencies_ms: list[float], elapsed_s: float) -> dict[str, Any]:
    return {
        "count": len(latencies_ms),
        "qps": round(len(latencies_ms) / max(elapsed_s, 1e-6), 2),
        "avg_ms": round(sum(latencies_ms) / max(1, len(latencies_ms)), 2),
        "p50_ms": percentile(latencies_ms, 50),
        "p95_ms": percentile(latencies_ms, 95),
        "p99_ms": percentile(latencies_ms, 99),
        "max_ms": round(max(latencies_ms), 2) if latencies_ms else 0.0,
    }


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


def capture_host_info(project: str) -> dict[str, Any]:
    nproc = subprocess.run(["nproc"], capture_output=True, text=True, check=False).stdout.strip()
    mem = subprocess.run(["free", "-m"], capture_output=True, text=True, check=False).stdout.strip()
    return {
        "cpu_cores": int(nproc) if nproc.isdigit() else nproc,
        "memory_mb": mem.splitlines()[1] if len(mem.splitlines()) > 1 else mem,
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


def capture_docker_stats(project: str) -> list[dict[str, str]]:
    proc = subprocess.run(
        [
            "docker",
            "stats",
            "--no-stream",
            "--format",
            "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    rows: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 4 and (parts[0].startswith(project) or "milvus" in parts[0]):
            rows.append(
                {
                    "container": parts[0],
                    "cpu": parts[1],
                    "mem_usage": parts[2],
                    "mem_pct": parts[3],
                }
            )
    return sorted(rows, key=lambda r: r["container"])


def http_json(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> tuple[int, dict[str, Any], float]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/json", **(headers or {})}
    if data is not None:
        req_headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            return resp.status, (json.loads(raw) if raw else {}), elapsed_ms
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {"raw": raw}
        return err.code, parsed, elapsed_ms


def measure_sse_delivery_latencies(
    base_url: str, headers: dict[str, str], task_id: str, timeout: float = 40.0
) -> list[dict[str, Any]]:
    """Measure end-to-end delivery latency from event.occurred_at to SSE frame receipt."""
    req = urllib.request.Request(
        f"{base_url}/api/v1/tasks/{task_id}/stream",
        headers={"Accept": "text/event-stream", **headers},
        method="GET",
    )
    samples: list[dict[str, Any]] = []
    deadline = time.time() + timeout
    with urllib.request.urlopen(req, timeout=timeout) as resp:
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
                    received_utc = dt.datetime.now(dt.timezone.utc)
                    parsed = json.loads("\n".join(data_lines))
                    ev = parsed.get("event") or {}
                    msg_type = str(ev.get("message_type", ""))
                    occ_raw = str(ev.get("occurred_at", ""))
                    if occ_raw:
                        occ_dt = dt.datetime.fromisoformat(occ_raw.replace("Z", "+00:00"))
                        delta_ms = max(0.0, (received_utc - occ_dt).total_seconds() * 1000.0)
                        samples.append({"message_type": msg_type, "delivery_ms": round(delta_ms, 2)})
                    if msg_type in {
                        "execution.finished.v1",
                        "execution.failed.v1",
                        "execution.cancelled.v1",
                        "execution.lost.v1",
                    }:
                        break
                data_lines = []
                continue
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip(" "))
    return samples


def run_sse_saturation_test(base_url: str, headers: dict[str, str], task_id: str) -> dict[str, Any]:
    """Hold 64 concurrent SSE streams (Semaphore(64)), verify #65..#69 get 429, then verify recovery."""
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    path = f"/api/v1/tasks/{task_id}/stream"
    conns: list[http.client.HTTPConnection] = []
    opened_200 = 0
    open_errors: list[Any] = []
    lock = threading.Lock()

    def open_one() -> None:
        nonlocal opened_200
        conn = http.client.HTTPConnection(host, port, timeout=15)
        try:
            conn.request("GET", path, headers={"Accept": "text/event-stream", **headers})
            resp = conn.getresponse()
            with lock:
                if resp.status == 200:
                    opened_200 += 1
                    conns.append(conn)
                else:
                    open_errors.append(resp.status)
                    conn.close()
        except Exception as exc:
            with lock:
                open_errors.append(type(exc).__name__)
            conn.close()

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
            futs = [pool.submit(open_one) for _ in range(64)]
            for fut in futs:
                fut.result()

        # Fire 5 overflow requests while all 64 permits are held (sending Accept: text/event-stream like EventSource).
        overflow_statuses: list[int] = []
        overflow_codes: list[str] = []
        sse_headers = {"Accept": "text/event-stream", **headers}
        for _ in range(5):
            st, body, _ = http_json(f"{base_url}{path}", headers=sse_headers, timeout=10.0)
            overflow_statuses.append(st)
            overflow_codes.append(str(body.get("code", "")))
    finally:
        for conn in conns:
            try:
                conn.close()
            except Exception:
                pass

    # Allow Tomcat/VirtualThreads a brief moment to detect client disconnect and release permits.
    recovery_status = 0
    for _ in range(15):
        conn = http.client.HTTPConnection(host, port, timeout=10)
        try:
            conn.request("GET", path, headers={"Accept": "text/event-stream", **headers})
            resp = conn.getresponse()
            recovery_status = resp.status
            conn.close()
            if recovery_status == 200:
                break
        except Exception:
            conn.close()
        time.sleep(0.5)

    return {
        "concurrent_held_target": 64,
        "concurrent_held_200": opened_200,
        "open_errors": open_errors,
        "overflow_statuses": overflow_statuses,
        "overflow_error_codes": overflow_codes,
        "all_overflow_429_stream_limit": (
            len(overflow_statuses) == 5
            and all(s == 429 for s in overflow_statuses)
            and all(c == "STREAM_LIMIT" for c in overflow_codes)
        ),
        "post_release_recovery_status": recovery_status,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="devpilot-m1-20261116")
    parser.add_argument("--control-url", default="http://127.0.0.1:38080")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    creds = json.loads(Path("deploy/m1/runtime/credentials.json").read_text(encoding="utf-8"))
    headers = {"Authorization": f"Bearer {creds['access_token']}"}
    tenant_id = "local"
    suffix = uuid.uuid4().hex[:8]
    project_id = f"bench-{suffix}"
    scope_digest = hashlib.sha256(
        json.dumps([tenant_id, project_id], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    report: dict[str, Any] = {
        "benchmark_id": project_id,
        "environment": capture_host_info(args.project),
        "docker_stats_baseline": capture_docker_stats(args.project),
        "suites": {},
    }

    try:
        # Provision isolated benchmark project + generous temporary project quota policy (20M tokens).
        docker_mysql(
            args.project,
            f"""
            INSERT INTO devpilot_control.project (tenant_id, project_id, config_version, knowledge_version)
            VALUES ('{tenant_id}', '{project_id}', 1, 'index-init-{suffix}');
            INSERT INTO devpilot_control.project_membership (tenant_id, project_id, user_id, role)
            VALUES ('{tenant_id}', '{project_id}', 'operator', 'ADMIN');
            INSERT INTO devpilot_control.quota_policy (tenant_id, scope_type, project_id, token_limit)
            VALUES ('{tenant_id}', 'PROJECT', '{project_id}', 20000000)
            ON DUPLICATE KEY UPDATE token_limit=20000000;
            """,
        )

        # Seed initial doc via provision, then upload 4 additional Markdown docs through real Knowledge Upload API.
        docs = {
            "retry-policy.md": "# Retry & Backoff Policy\n\n## HTTP Retries\nIdempotent HTTP calls retry up to 3 times with exponential backoff (0.5s, 1s, 2s) honoring Retry-After headers.\n\n## Circuit Breaker\nModelCircuitBreaker opens after 5 transient failures in 60 seconds and probes half-open after 60s.\n",
            "milvus-rag.md": "# Milvus v3 Hybrid RAG\n\n## Incremental Sync\nDocuments are chunked by Markdown heading trees without breaking fenced code blocks. Unchanged content_hash files are skipped during embedding.\n\n## Hybrid Scoring\nDense COSINE scores from Milvus v3 and Okapi BM25 lexical scores are fused via RRF(k=60) and optionally reranked by ONNX Cross-Encoder.\n",
            "sse-pubsub.md": "# Event-Driven SSE Streaming\n\n## Redis Pub/Sub\nTaskProjectionService publishes task event signals to devpilot:task-events:v1 after MySQL commit, waking local and remote SseEmitter streams immediately.\n\n## Replay\nLast-Event-ID cursors replay authoritative persisted rows from task_event with zero duplicates.\n",
            "checkpoint-resume.md": "# Step-Level Checkpoints\n\n## Recovery\nWorkflow saves Planner (step 1) and EvidenceMerged (step 2) checkpoints into m7_step_checkpoint under active lease guard. Failed or lost executions resume skipping completed steps.\n\n## TTL Reaper\nAgent reaper prunes completed checkpoints older than 24h and stale checkpoints older than 7 days.\n",
            "security-guardrails.md": "# Indirect Prompt Injection Guardrails\n\n## Untrusted Input Scanning\nPR descriptions, GitHub issues, and workspace code comments are scanned for instruction override, privilege hijack, delimiter breakout, and secret exfiltration.\n",
        }
        seed_script = f"""
import json, pathlib
from devpilot_engine.runtime.resources import provision

p = pathlib.Path('/tmp/bench_seed_{suffix}.md')
p.write_text({json.dumps(docs["retry-policy.md"])}, encoding='utf-8')
res = provision('{tenant_id}', '{project_id}', 1, p)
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
                seed_script,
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
        for fname, content in docs.items():
            if fname == "retry-policy.md":
                continue
            st, job, _ = http_json(
                f"{args.control_url}/api/v1/knowledge/documents",
                method="POST",
                headers={**headers, "Idempotency-Key": f"bench-doc-{suffix}-{fname}"},
                body={"project_id": project_id, "filename": fname, "content": content},
            )
            assert st == 202, (fname, st, job)
            job_id = job["job_id"]
            j_deadline = time.time() + 60.0
            while time.time() < j_deadline:
                _, jstate, _ = http_json(
                    f"{args.control_url}/api/v1/knowledge/jobs/{job_id}", headers=headers
                )
                if jstate.get("status") == "SUCCEEDED":
                    break
                if jstate.get("status") == "FAILED":
                    raise RuntimeError(f"Doc upload job failed for {fname}: {jstate}")
                time.sleep(0.5)

        # =========================================================================
        # SUITE 1: Hybrid RAG Stepped Read Load (Milvus v3 + Okapi BM25)
        # =========================================================================
        rag_queries = [
            "Milvus v3 incremental sync and RRF hybrid scoring",
            "HTTP retry backoff and circuit breaker threshold",
            "Redis Pub/Sub SSE event wake-up and Last-Event-ID replay",
            "Step-level checkpoint resume and TTL reaper retention",
            "Indirect prompt injection guardrails and secret redaction",
            "只根据项目文档总结检查点恢复与混合检索架构",
        ]
        # Warm up 3 requests so ONNX model is resident before timing steady-state.
        for idx in range(3):
            st, _, _ = http_json(
                f"{args.control_url}/api/v1/knowledge/search",
                method="POST",
                headers=headers,
                body={"project_id": project_id, "query": rag_queries[idx], "limit": 5},
            )
            assert st == 200, f"RAG warmup failed with HTTP {st}"

        rag_steps: list[dict[str, Any]] = []
        rag_peak_stats: list[dict[str, str]] = []
        for concurrency in (5, 10, 20):
            duration_s = 15.0
            stop_at = time.perf_counter() + duration_s
            latencies: list[float] = []
            errors = 0
            milvus_bm25_hits = 0
            lock = threading.Lock()
            counter = [0]

            def rag_worker() -> None:
                nonlocal errors, milvus_bm25_hits
                while time.perf_counter() < stop_at:
                    with lock:
                        q_idx = counter[0]
                        counter[0] += 1
                    st, body, ms = http_json(
                        f"{args.control_url}/api/v1/knowledge/search",
                        method="POST",
                        headers=headers,
                        body={
                            "project_id": project_id,
                            "query": rag_queries[q_idx % len(rag_queries)],
                            "limit": 5,
                        },
                        timeout=30.0,
                    )
                    with lock:
                        if st == 200:
                            latencies.append(ms)
                            items = body.get("items") or body.get("results") or []
                            if any(
                                isinstance(it, dict) and "milvus" in str(it.get("retrieval_method", ""))
                                for it in items
                            ):
                                milvus_bm25_hits += 1
                        else:
                            errors += 1

            t0 = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                futs = [pool.submit(rag_worker) for _ in range(concurrency)]
                if concurrency == 20:
                    time.sleep(6.0)
                    rag_peak_stats = capture_docker_stats(args.project)
                for fut in futs:
                    fut.result()
            elapsed = time.perf_counter() - t0
            rag_steps.append(
                {
                    "concurrency": concurrency,
                    "duration_s": round(elapsed, 2),
                    **summarize_latencies(latencies, elapsed),
                    "errors": errors,
                    "error_rate": round(errors / max(1, len(latencies) + errors), 4),
                    "milvus_hit_ratio": round(milvus_bm25_hits / max(1, len(latencies)), 4),
                }
            )
        # 1B. Cold / unique query path (bypasses L1/L2 embedding cache via unique nonce per request)
        cold_rag_steps: list[dict[str, Any]] = []
        for concurrency in (5, 10):
            duration_s = 10.0
            stop_at = time.perf_counter() + duration_s
            latencies = []
            errors = 0
            milvus_bm25_hits = 0
            lock = threading.Lock()
            counter = [0]

            def cold_rag_worker() -> None:
                nonlocal errors, milvus_bm25_hits
                while time.perf_counter() < stop_at:
                    with lock:
                        q_idx = counter[0]
                        counter[0] += 1
                    unique_query = f"{rag_queries[q_idx % len(rag_queries)]} cold-probe-{suffix}-{concurrency}-{q_idx}"
                    st, body, ms = http_json(
                        f"{args.control_url}/api/v1/knowledge/search",
                        method="POST",
                        headers=headers,
                        body={
                            "project_id": project_id,
                            "query": unique_query,
                            "limit": 5,
                        },
                        timeout=30.0,
                    )
                    with lock:
                        if st == 200:
                            latencies.append(ms)
                            items = body.get("items") or body.get("results") or []
                            if any(
                                isinstance(it, dict) and "milvus" in str(it.get("retrieval_method", ""))
                                for it in items
                            ):
                                milvus_bm25_hits += 1
                        else:
                            errors += 1

            t0 = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                futs = [pool.submit(cold_rag_worker) for _ in range(concurrency)]
                for fut in futs:
                    fut.result()
            elapsed = time.perf_counter() - t0
            cold_rag_steps.append(
                {
                    "concurrency": concurrency,
                    "duration_s": round(elapsed, 2),
                    **summarize_latencies(latencies, elapsed),
                    "errors": errors,
                    "error_rate": round(errors / max(1, len(latencies) + errors), 4),
                    "milvus_hit_ratio": round(milvus_bm25_hits / max(1, len(latencies)), 4),
                }
            )

        report["suites"]["rag_hybrid_search"] = {
            "steps": rag_steps,
            "cold_unique_steps": cold_rag_steps,
            "peak_docker_stats_c20": rag_peak_stats,
        }

        # =========================================================================
        # SUITE 2: SSE Delivery Latency (Redis Pub/Sub) + 64-Stream Saturation
        # =========================================================================
        all_delivery_ms: list[float] = []
        delta_delivery_ms: list[float] = []
        sse_sample_task_id = ""
        for run_idx in range(5):
            st, created, _ = http_json(
                f"{args.control_url}/api/v1/tasks",
                method="POST",
                headers={**headers, "Idempotency-Key": f"bench-sse-{suffix}-{run_idx}"},
                body={
                    "project_id": project_id,
                    "message": "仅根据项目文档总结 Redis Pub/Sub SSE 推送机制。",
                },
            )
            assert st == 202, (st, created)
            tid = created["task_id"]
            sse_sample_task_id = tid
            samples = measure_sse_delivery_latencies(args.control_url, headers, tid)
            for item in samples:
                # Exclude accepted (created before SSE connected) so we measure live Pub/Sub push latency.
                if item["message_type"] != "execution.accepted.v1":
                    all_delivery_ms.append(item["delivery_ms"])
                if item["message_type"] == "execution.output_delta.v1":
                    delta_delivery_ms.append(item["delivery_ms"])

        saturation = run_sse_saturation_test(args.control_url, headers, sse_sample_task_id)
        report["suites"]["sse_pubsub_and_limits"] = {
            "live_event_delivery_latency_ms": summarize_latencies(all_delivery_ms, 1.0),
            "output_delta_delivery_latency_ms": summarize_latencies(delta_delivery_ms, 1.0),
            "saturation_64_and_429": saturation,
        }

        # =========================================================================
        # SUITE 3: Task Ingestion Stepped Load (10 -> 25 -> 40) + 20-way Idempotency Storm
        # =========================================================================
        # 3A. 20-way concurrent identical Idempotency-Key storm
        storm_key = f"bench-idem-storm-{suffix}"
        storm_ids: list[str] = []
        storm_statuses: list[int] = []
        storm_latencies: list[float] = []
        storm_lock = threading.Lock()

        def storm_call() -> None:
            st, body, ms = http_json(
                f"{args.control_url}/api/v1/tasks",
                method="POST",
                headers={**headers, "Idempotency-Key": storm_key},
                body={"project_id": project_id, "message": "仅根据项目文档总结熔断器策略。"},
            )
            with storm_lock:
                storm_statuses.append(st)
                storm_latencies.append(ms)
                if body.get("task_id"):
                    storm_ids.append(body["task_id"])

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            futs = [pool.submit(storm_call) for _ in range(20)]
            for fut in futs:
                fut.result()
        storm_elapsed = time.perf_counter() - t0
        unique_storm_ids = sorted(set(storm_ids))

        # 3B. Stepped unique task ingestion: c=10 (10 tasks), c=25 (25 tasks), c=40 (40 tasks)
        ingest_steps: list[dict[str, Any]] = []
        created_task_ids: list[str] = list(unique_storm_ids)
        ingest_peak_stats: list[dict[str, str]] = []
        drain_start = time.perf_counter()

        for concurrency in (10, 25, 40):
            latencies = []
            statuses: dict[int, int] = {}
            step_ids: list[str] = []
            lock = threading.Lock()

            def submit_one(i: int) -> None:
                st, body, ms = http_json(
                    f"{args.control_url}/api/v1/tasks",
                    method="POST",
                    headers={**headers, "Idempotency-Key": f"bench-ing-{suffix}-c{concurrency}-{i}"},
                    body={
                        "project_id": project_id,
                        "message": f"仅根据项目文档总结第 {i} 项重试与检查点规范。",
                    },
                )
                with lock:
                    statuses[st] = statuses.get(st, 0) + 1
                    if st == 202:
                        latencies.append(ms)
                        if body.get("task_id"):
                            step_ids.append(body["task_id"])

            t_step = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                futs = [pool.submit(submit_one, i) for i in range(concurrency)]
                for fut in futs:
                    fut.result()
            step_elapsed = time.perf_counter() - t_step
            created_task_ids.extend(step_ids)
            if concurrency == 40:
                ingest_peak_stats = capture_docker_stats(args.project)
            ingest_steps.append(
                {
                    "concurrency": concurrency,
                    "requests": concurrency,
                    "duration_s": round(step_elapsed, 3),
                    "status_counts": statuses,
                    **summarize_latencies(latencies, step_elapsed),
                }
            )

        # Wait for agent-worker to drain all created tasks (up to 180s).
        deadline = time.time() + 180.0
        terminal_states: dict[str, dict[str, Any]] = {}
        pending = set(created_task_ids)
        while pending and time.time() < deadline:
            for tid in list(pending):
                st, task, _ = http_json(f"{args.control_url}/api/v1/tasks/{tid}", headers=headers)
                if st == 200 and task.get("lifecycle") in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                    terminal_states[tid] = task
                    pending.remove(tid)
            if pending:
                time.sleep(0.8)
        drain_elapsed = time.perf_counter() - drain_start

        succeeded_cnt = sum(
            1
            for t in terminal_states.values()
            if t.get("lifecycle") == "SUCCEEDED" and t.get("task_completed") is True
        )
        complete_coverage_cnt = sum(
            1 for t in terminal_states.values() if t.get("event_coverage") == "complete"
        )
        failed_cnt = sum(1 for t in terminal_states.values() if t.get("lifecycle") != "SUCCEEDED")

        report["suites"]["task_ingestion_and_drain"] = {
            "idempotency_storm_20": {
                "concurrency": 20,
                "unique_task_ids_created": len(unique_storm_ids),
                "status_202_or_200_count": sum(1 for s in storm_statuses if s in (200, 202)),
                "zero_duplicates": len(unique_storm_ids) == 1,
                **summarize_latencies(storm_latencies, storm_elapsed),
            },
            "stepped_ingestion": ingest_steps,
            "async_worker_drain": {
                "total_unique_tasks": len(created_task_ids),
                "drained_tasks": len(terminal_states),
                "still_pending": len(pending),
                "succeeded_and_completed": succeeded_cnt,
                "failed_or_cancelled": failed_cnt,
                "event_coverage_complete": complete_coverage_cnt,
                "drain_elapsed_s": round(drain_elapsed, 2),
                "effective_tasks_per_sec": round(len(terminal_states) / max(drain_elapsed, 1e-6), 2),
            },
            "peak_docker_stats_c40": ingest_peak_stats,
        }

        report["docker_stats_post"] = capture_docker_stats(args.project)
        output_text = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(output_text, encoding="utf-8")
        print(output_text)
    finally:
        # Clean up temporary benchmark project, quotas, checkpoints, Milvus vectors, and workspace files.
        try:
            docker_mysql(
                args.project,
                f"""
                DELETE FROM devpilot_engine.m7_step_checkpoint WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_engine.m6_quota_call WHERE execution_id IN (SELECT execution_id FROM devpilot_engine.execution_job WHERE tenant_id='{tenant_id}' AND project_id='{project_id}');
                DELETE FROM devpilot_engine.m3_model_call WHERE execution_id IN (SELECT execution_id FROM devpilot_engine.execution_job WHERE tenant_id='{tenant_id}' AND project_id='{project_id}');
                DELETE FROM devpilot_engine.m4_tool_call WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_engine.engine_event WHERE execution_id IN (SELECT execution_id FROM devpilot_engine.execution_job WHERE tenant_id='{tenant_id}' AND project_id='{project_id}');
                DELETE FROM devpilot_engine.engine_artifact WHERE execution_id IN (SELECT execution_id FROM devpilot_engine.execution_job WHERE tenant_id='{tenant_id}' AND project_id='{project_id}');
                DELETE FROM devpilot_engine.m3_native_binding WHERE execution_id IN (SELECT execution_id FROM devpilot_engine.execution_job WHERE tenant_id='{tenant_id}' AND project_id='{project_id}');
                DELETE FROM devpilot_engine.execution_job WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_engine.m3_runtime WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_engine.m3_document WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_engine.m4_document_version WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.task_event WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.quota_policy WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.quota_bucket WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.project_membership WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                DELETE FROM devpilot_control.project WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';
                """,
            )
            http_json(
                "http://127.0.0.1:19530/v2/vectordb/entities/delete",
                method="POST",
                body={
                    "dbName": "devpilot",
                    "collectionName": "devpilot_knowledge_chunks",
                    "filter": f'project_scope == "{scope_digest}"',
                },
                timeout=10.0,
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
                    f"import shutil, pathlib; shutil.rmtree(pathlib.Path('/var/lib/devpilot/{scope_digest}'), ignore_errors=True)",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
        except Exception:
            pass


if __name__ == "__main__":
    main()
