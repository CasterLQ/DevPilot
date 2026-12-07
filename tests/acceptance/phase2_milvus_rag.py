"""Live VM acceptance for Phase 2: Milvus v3 incremental indexing, hybrid retrieval, context manifest, and memory."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.parse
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


def wait_job(base: str, headers: dict, job_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, job = http_json(f"{base}/api/v1/knowledge/jobs/{job_id}", headers=headers)
        if job.get("status") in {"SUCCEEDED", "FAILED"}:
            return job
        time.sleep(1.0)
    raise TimeoutError(f"Knowledge job {job_id} did not finish within {timeout}s")


def wait_task(base: str, headers: dict, task_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, task = http_json(f"{base}/api/v1/tasks/{task_id}", headers=headers)
        if task.get("lifecycle") in {"SUCCEEDED", "FAILED", "CANCELLED"}:
            return task
        time.sleep(1.0)
    raise TimeoutError(f"Task {task_id} did not reach terminal state within {timeout}s")


def milvus_query(filter_expr: str) -> list[dict]:
    _, body = http_json(
        "http://127.0.0.1:19530/v2/vectordb/entities/query",
        method="POST",
        body={
            "dbName": "devpilot",
            "collectionName": "devpilot_knowledge_chunks",
            "filter": filter_expr,
            "outputFields": ["chunk_id", "project_scope", "source", "content_hash", "section_path"],
            "limit": 500,
            "consistencyLevel": "Strong",
        },
    )
    if body.get("code") != 0:
        raise RuntimeError(f"Milvus query failed: {body}")
    return body.get("data") or []


def milvus_delete(filter_expr: str) -> None:
    http_json(
        "http://127.0.0.1:19530/v2/vectordb/entities/delete",
        method="POST",
        body={
            "dbName": "devpilot",
            "collectionName": "devpilot_knowledge_chunks",
            "filter": filter_expr,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="devpilot-m1-20261116")
    parser.add_argument("--control-url", default="http://127.0.0.1:38080")
    parser.add_argument("--engine-url", default="http://127.0.0.1:38081")
    args = parser.parse_args()

    creds = json.loads(Path("deploy/m1/runtime/credentials.json").read_text(encoding="utf-8"))
    token = creds["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Verify engine readiness reports Milvus backend
    status, ready = http_json(f"{args.engine_url}/health/ready")
    assert status == 200 and ready.get("vector_backend") == "milvus", f"Expected milvus backend, got {ready}"

    suffix = uuid.uuid4().hex[:8]
    project_id = f"phase2-{suffix}"
    tenant_id = "local"
    scope_digest = hashlib.sha256(
        json.dumps([tenant_id, project_id], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    evidence: dict = {
        "project_id": project_id,
        "scope_digest": scope_digest,
        "engine_ready": ready,
        "checks": {},
    }

    try:
        # Provision isolated test project in control DB and engine DB
        docker_mysql(
            args.project,
            f"""
            INSERT INTO devpilot_control.project (tenant_id, project_id, config_version, knowledge_version)
            VALUES ('{tenant_id}', '{project_id}', 1, 'index-init-{suffix}');
            INSERT INTO devpilot_control.project_membership (tenant_id, project_id, user_id, role)
            VALUES ('{tenant_id}', '{project_id}', 'operator', 'ADMIN');
            """,
        )
        # Seed initial runtime generation via resource-worker container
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
                (
                    "import json, pathlib; "
                    "from devpilot_engine.runtime.resources import provision; "
                    "p = pathlib.Path('/tmp/phase2_seed.md'); "
                    "p.write_text('# Seed Overview\\nInitial baseline doc for phase2.', encoding='utf-8'); "
                    f"print(json.dumps(provision('{tenant_id}', '{project_id}', 1, p)))"
                ),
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
        evidence["seeded"] = seeded

        # 2. Upload Doc A (structured Markdown with headings + fenced code)
        doc_a = (
            "# Reliability Guide\n\n"
            "## Retry Strategy\n"
            "Use bounded retries with jitter token `PHASE2_RETRY_ALPHA_901`.\n\n"
            "```python\n"
            "# comment inside fence should not become heading\n"
            "MAX_RETRIES = 3\n"
            "```\n"
        )
        t0 = time.perf_counter()
        st, j1 = http_json(
            f"{args.control_url}/api/v1/knowledge/documents",
            method="POST",
            headers={**headers, "Idempotency-Key": f"phase2-up-a-{suffix}"},
            body={"project_id": project_id, "filename": "reliability-guide.md", "content": doc_a},
        )
        assert st == 202, j1
        r1 = wait_job(args.control_url, headers, j1["job_id"])
        t_up_a = round(time.perf_counter() - t0, 3)
        assert r1["status"] == "SUCCEEDED", r1

        # 3. Upload Doc B — must skip Seed + Doc A and embed ONLY Doc B!
        doc_b = (
            "# Vector Architecture\n\n"
            "## Milvus Incremental Sync\n"
            "DevPilot uses Milvus v3 incremental upsert token `PHASE2_MILVUS_BETA_777` with tenant scope filtering.\n"
        )
        t0 = time.perf_counter()
        st, j2 = http_json(
            f"{args.control_url}/api/v1/knowledge/documents",
            method="POST",
            headers={**headers, "Idempotency-Key": f"phase2-up-b-{suffix}"},
            body={"project_id": project_id, "filename": "vector-arch.md", "content": doc_b},
        )
        assert st == 202, j2
        r2 = wait_job(args.control_url, headers, j2["job_id"])
        t_up_b = round(time.perf_counter() - t0, 3)
        assert r2["status"] == "SUCCEEDED", r2

        # Read .index-state.json for generation of Doc B to verify sync_stats!
        state_proc = subprocess.run(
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
                    "import json; from devpilot_engine.storage.database import database; "
                    "from pathlib import Path; "
                    "conn = database(); cur = conn.cursor(); "
                    f"cur.execute(\"SELECT settings_json FROM m3_runtime WHERE tenant_id='{tenant_id}' AND project_id='{project_id}' ORDER BY config_version DESC LIMIT 1\"); "
                    "rec = json.loads(cur.fetchone()['settings_json']); "
                    "print((Path(rec['vectors'])/'.index-state.json').read_text())"
                ),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        state_after_b = json.loads(state_proc.stdout.strip())
        assert state_after_b["backend"] == "milvus", state_after_b
        assert state_after_b["sync_stats"]["embedded_docs"] == 1, state_after_b
        assert state_after_b["sync_stats"]["skipped_docs"] >= 2, state_after_b
        evidence["checks"]["incremental_upload"] = {
            "upload_a_seconds": t_up_a,
            "upload_b_seconds": t_up_b,
            "state_after_b": state_after_b,
        }

        # Verify Milvus rows contain section_path breadcrumbs & strict scope isolation
        rows_in_milvus = milvus_query(f'project_scope == "{scope_digest}"')
        section_paths = {r["section_path"] for r in rows_in_milvus}
        assert "Reliability Guide > Retry Strategy" in section_paths, section_paths
        assert "Vector Architecture > Milvus Incremental Sync" in section_paths, section_paths
        assert milvus_query('project_scope == "foreign-nonexistent-scope"') == []
        evidence["checks"]["milvus_chunks"] = {
            "chunk_count": len(rows_in_milvus),
            "section_paths": sorted(section_paths),
        }

        # 4. Hybrid Search via Java API
        _, search_res = http_json(
            f"{args.control_url}/api/v1/knowledge/search",
            method="POST",
            headers=headers,
            body={"project_id": project_id, "query": "PHASE2_MILVUS_BETA_777 Milvus incremental upsert", "limit": 5},
        )
        items = search_res.get("items") or []
        assert items and items[0]["source"] == "vector-arch.md", items
        assert "milvus" in items[0].get("retrieval_method", ""), items[0]
        assert items[0]["content_hash"] == hashlib.sha256(doc_b.encode("utf-8")).hexdigest()
        evidence["checks"]["hybrid_search"] = {
            "top_source": items[0]["source"],
            "retrieval_method": items[0].get("retrieval_method"),
            "score": items[0].get("score"),
            "dense_score": items[0].get("dense_score"),
            "lexical_score": items[0].get("lexical_score"),
            "section_path": items[0].get("section_path"),
        }

        # 5. Incremental Delete of Doc A
        t0 = time.perf_counter()
        st, j3 = http_json(
            f"{args.control_url}/api/v1/knowledge/documents/reliability-guide.md?project_id={urllib.parse.quote(project_id)}",
            method="DELETE",
            headers={**headers, "Idempotency-Key": f"phase2-del-a-{suffix}"},
        )
        assert st == 202, j3
        r3 = wait_job(args.control_url, headers, j3["job_id"])
        t_del_a = round(time.perf_counter() - t0, 3)
        assert r3["status"] == "SUCCEEDED", r3

        rows_after_del = milvus_query(f'project_scope == "{scope_digest}"')
        assert all(r["source"] != "reliability-guide.md" for r in rows_after_del), rows_after_del
        _, search_deleted = http_json(
            f"{args.control_url}/api/v1/knowledge/search",
            method="POST",
            headers=headers,
            body={"project_id": project_id, "query": "PHASE2_RETRY_ALPHA_901", "limit": 5},
        )
        assert all(item["source"] != "reliability-guide.md" for item in search_deleted.get("items", [])), search_deleted
        evidence["checks"]["incremental_delete"] = {
            "delete_a_seconds": t_del_a,
            "remaining_sources_in_milvus": sorted({r["source"] for r in rows_after_del}),
        }

        # 6. Full End-to-End Task Execution reading from Milvus + upgraded ContextManager
        st, receipt = http_json(
            f"{args.control_url}/api/v1/tasks",
            method="POST",
            headers={**headers, "Idempotency-Key": f"phase2-task-{suffix}"},
            body={
                "project_id": project_id,
                "message": "只根据项目文档，说明 PHASE2_MILVUS_BETA_777 与 Milvus 增量同步方案，并给出证据来源。",
            },
        )
        assert st == 202, receipt
        finished = wait_task(args.control_url, headers, receipt["task_id"])
        assert finished["lifecycle"] == "SUCCEEDED", finished
        assert finished["outcome"] == "completed" and finished["task_completed"] is True, finished
        _, report = http_json(f"{args.control_url}/api/v1/tasks/{receipt['task_id']}/report", headers=headers)
        doc_sources = [d.get("source") for d in report.get("documents", [])]
        assert "vector-arch.md" in doc_sources, report
        manifests = report.get("context_manifest") or {}
        first_manifest = next(iter(manifests.values())) if isinstance(manifests, dict) and manifests else {}
        assert first_manifest.get("tokenizer_backend"), manifests
        assert first_manifest.get("prefix_hash"), manifests
        evidence["checks"]["e2e_task"] = {
            "task_id": receipt["task_id"],
            "lifecycle": finished["lifecycle"],
            "outcome": finished["outcome"],
            "task_completed": finished["task_completed"],
            "cited_sources": doc_sources,
            "sample_context_manifest_meta": {
                "tokenizer_backend": first_manifest.get("tokenizer_backend"),
                "prefix_hash": first_manifest.get("prefix_hash"),
                "cacheable_prefix_tokens": first_manifest.get("cacheable_prefix_tokens"),
                "tokens_before_compression": first_manifest.get("tokens_before_compression"),
                "compression_saved_tokens": first_manifest.get("compression_saved_tokens"),
            },
        }

        print(json.dumps(evidence, ensure_ascii=False, indent=2))
    finally:
        try:
            milvus_delete(f'project_scope == "{scope_digest}"')
        except Exception:
            pass
        try:
            docker_mysql(
                args.project,
                f"UPDATE devpilot_control.project SET enabled=false WHERE tenant_id='{tenant_id}' AND project_id='{project_id}';",
            )
        except Exception:
            pass


if __name__ == "__main__":
    main()
