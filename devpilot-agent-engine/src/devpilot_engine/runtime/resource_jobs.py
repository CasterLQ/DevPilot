"""Durable resource inbox and immutable index building, without model calls."""

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from hashlib import sha256
from pathlib import Path

from devpilot_engine.analysis.scope import digest
from devpilot_engine.api.resource_contracts import ResourceCommand, filename
from devpilot_engine.knowledge_limits import MAX_DOCUMENT_BYTES
from devpilot_engine.serialization import encode
from devpilot_engine.storage.database import database, migrate


def authorize(scope):
    request = urllib.request.Request(
        os.environ["DEVPILOT_CONTROL_URL"].rstrip("/")
        + "/internal/v1/resources/authorize",
        data=encode(scope),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["DEVPILOT_CONTROL_TOKEN"],
        },
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        if json.loads(response.read(4096)).get("authorized") is not True:
            raise ValueError("RESOURCE_NOT_AUTHORIZED")


def registered(scope):
    from devpilot_engine.runtime.resources import resolve

    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT knowledge_version FROM m3_runtime WHERE tenant_id=%s AND project_id=%s AND config_version=%s AND enabled",
            (scope["tenant_id"], scope["project_id"], scope["config_version"]),
        )
        row = cursor.fetchone()
    if not row:
        raise ValueError("UNREGISTERED_RUNTIME")
    command = {
        "tenant_id": scope["tenant_id"],
        "project_id": scope["project_id"],
        "payload": {
            "project_config_version": scope["config_version"],
            "knowledge_version": row["knowledge_version"],
        },
    }
    return resolve(command)


def inventory(scope):
    record = registered(scope)
    catalog = json.loads(
        (Path(record["vectors"]) / "project-documents.json").read_text(encoding="utf-8")
    )
    result = []
    for item in catalog:
        name = filename(item["source"])
        path = Path(record["docs"]) / name
        if (
            path.is_symlink()
            or sha256(path.read_bytes()).hexdigest() != item["content_hash"]
        ):
            raise ValueError("DOCUMENT_HASH_MISMATCH")
        result.append(
            {
                "filename": name,
                "content_hash": item["content_hash"],
                "size_bytes": len(item["content"].encode("utf-8")),
                "content": item["content"],
            }
        )
    return result


def accept(command):
    ResourceCommand.model_validate(command)
    if command["target_version"] != command["config_version"] + 1:
        raise ValueError("INVALID_TARGET_VERSION")
    wire = encode(command).decode()
    fingerprint = sha256(wire.encode()).hexdigest()
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "INSERT IGNORE INTO m4_resource_job(job_id,command_hash,command_json) VALUES (%s,%s,%s)",
            (command["job_id"], fingerprint, wire),
        )
        cursor.execute(
            "SELECT * FROM m4_resource_job WHERE job_id=%s", (command["job_id"],)
        )
        row = cursor.fetchone()
        if row["command_hash"] != fingerprint:
            raise ValueError("RESOURCE_JOB_CONFLICT")
        conn.commit()
    return {
        "job_id": row["job_id"],
        "status": row["status"],
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
        "error_code": row["error_code"],
    }


def build(command):
    from devpilot_engine.analysis.embedding import get_embedder
    from devpilot_engine.analysis.milvus_store import get_milvus_store, vector_backend

    authorize(command)
    record = registered(command)
    baseline = {item["filename"]: item for item in inventory(command)}
    project_scope = digest([command["tenant_id"], command["project_id"]])
    root = Path(os.environ.get("DEVPILOT_DATA_ROOT", "/var/lib/devpilot")) / project_scope
    generation = "index-" + str(uuid.uuid4())
    directory = root / "generations" / generation
    docs, vectors = directory / "documents", directory / "vectors"
    docs.mkdir(parents=True)
    vectors.mkdir()
    entries = []
    for metadata in command["documents"]:
        name = filename(metadata["filename"])
        content = None
        if command["action"] == "UPLOAD" and command["input"]["filename"] == name:
            content = command["input"]["content"]
        else:
            with database() as conn, conn.cursor() as cursor:
                cursor.execute(
                    "SELECT content FROM m4_document_blob WHERE tenant_id=%s AND project_id=%s AND filename=%s AND content_hash=%s",
                    (
                        command["tenant_id"],
                        command["project_id"],
                        name,
                        metadata["content_hash"],
                    ),
                )
                saved = cursor.fetchone()
            content = (
                saved["content"] if saved else baseline.get(name, {}).get("content")
            )
        if not isinstance(content, str) or not content.strip() or "\0" in content:
            raise ValueError("INVALID_DOCUMENT_CONTENT")
        raw = content.encode("utf-8")
        if (
            len(raw) != metadata["size_bytes"]
            or len(raw) > MAX_DOCUMENT_BYTES
            or sha256(raw).hexdigest() != metadata["content_hash"]
        ):
            raise ValueError("DOCUMENT_HASH_MISMATCH")
        (docs / name).write_bytes(raw)
        entries.append(
            {
                "source": name,
                "content": content,
                "project_id": project_scope,
                "content_hash": metadata["content_hash"],
                "evidence_id": f"knowledge:{project_scope}:{name}:{metadata['content_hash'][:12]}",
            }
        )
    backend = vector_backend()
    index_state = {"status": "ready", "job_id": command["job_id"], "backend": backend}
    if backend == "milvus":
        embedder = get_embedder()
        stats = get_milvus_store().sync_documents(
            project_scope,
            entries,
            embedder.get_embedding,
            force_reindex=(command["action"] == "REINDEX"),
        )
        index_state["sync_stats"] = {
            "embedded_docs": stats.embedded_docs,
            "skipped_docs": stats.skipped_docs,
            "deleted_docs": stats.deleted_docs,
            "upserted_chunks": stats.upserted_chunks,
        }
    else:
        from agno.knowledge.knowledge import Knowledge
        from agno.vectordb.lancedb import LanceDb

        db = LanceDb(
            uri=str(vectors),
            table_name="project_docs",
            embedder=get_embedder(),
        )
        knowledge = Knowledge(vector_db=db)
        for entry in entries:
            knowledge.insert(
                name=entry["source"],
                text_content=entry["content"],
                metadata={k: v for k, v in entry.items() if k != "content"},
            )
            if not db.name_exists(entry["source"]):
                raise RuntimeError("INDEX_READBACK_FAILED")
    (vectors / "project-documents.json").write_text(
        json.dumps(entries), encoding="utf-8"
    )
    (vectors / ".index-state.json").write_text(
        json.dumps(index_state), encoding="utf-8"
    )
    (vectors / ".published").write_text(generation)
    authorize(command)
    record.update(docs=str(docs), vectors=str(vectors), resource_managed=True)
    record.pop("config_version", None)
    record.pop("knowledge_version", None)
    result = {
        "config_version": command["target_version"],
        "knowledge_version": generation,
        "document_count": len(entries),
    }
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO m3_runtime VALUES (%s,%s,%s,%s,%s,true) ON DUPLICATE KEY UPDATE knowledge_version=VALUES(knowledge_version),settings_json=VALUES(settings_json),enabled=true",
            (
                command["tenant_id"],
                command["project_id"],
                command["target_version"],
                generation,
                json.dumps(record),
            ),
        )
        cursor.execute(
            "DELETE FROM m4_document_version WHERE tenant_id=%s AND project_id=%s AND config_version=%s",
            (command["tenant_id"], command["project_id"], command["target_version"]),
        )
        for item in entries:
            cursor.execute(
                "INSERT IGNORE INTO m4_document_blob VALUES (%s,%s,%s,%s,%s)",
                (
                    command["tenant_id"],
                    command["project_id"],
                    item["source"],
                    item["content_hash"],
                    item["content"],
                ),
            )
            cursor.execute(
                "INSERT INTO m4_document_version VALUES (%s,%s,%s,%s,%s)",
                (
                    command["tenant_id"],
                    command["project_id"],
                    command["target_version"],
                    item["source"],
                    item["content_hash"],
                ),
            )
        cursor.execute(
            "UPDATE m4_resource_job SET status='READY',result_json=%s WHERE job_id=%s",
            (json.dumps(result), command["job_id"]),
        )
        conn.commit()


def execute_one():
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT job_id FROM m4_resource_job WHERE status IN ('ACCEPTED','RUNNING') ORDER BY created_at LIMIT 10"
        )
        jobs = cursor.fetchall()
    for row in jobs:
        with database() as conn, conn.cursor() as cursor:
            lock = "m4-" + row["job_id"]
            cursor.execute("SELECT GET_LOCK(%s,0) AS acquired", (lock,))
            if cursor.fetchone()["acquired"] != 1:
                continue
            try:
                cursor.execute(
                    "SELECT status,command_json FROM m4_resource_job WHERE job_id=%s",
                    (row["job_id"],),
                )
                claimed = cursor.fetchone()
                if claimed["status"] not in ("ACCEPTED", "RUNNING"):
                    continue
                cursor.execute(
                    "UPDATE m4_resource_job SET status='RUNNING' WHERE job_id=%s",
                    (row["job_id"],),
                )
                conn.commit()
                try:
                    build(json.loads(claimed["command_json"]))
                except Exception as error:
                    code = (
                        "RESOURCE_AUTHORIZATION_CHANGED"
                        if isinstance(error, urllib.error.HTTPError)
                        and error.code < 500
                        else "INDEX_BUILD_FAILED"
                    )
                    cursor.execute(
                        "UPDATE m4_resource_job SET status='FAILED',error_code=%s WHERE job_id=%s",
                        (code, row["job_id"]),
                    )
                    conn.commit()
                    print(
                        json.dumps(
                            {
                                "resource_job": row["job_id"],
                                "error_type": type(error).__name__,
                                "code": code,
                            }
                        ),
                        flush=True,
                    )
                return True
            finally:
                cursor.execute("SELECT RELEASE_LOCK(%s)", (lock,))
    return False


def main():
    migrate()
    while True:
        if not execute_one():
            time.sleep(1)


if __name__ == "__main__":
    main()
