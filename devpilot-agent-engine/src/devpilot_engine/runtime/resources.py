"""Operator-provisioned, immutable retrieval generations scoped to a tenant/project."""

import argparse
import json
import os
import uuid
from hashlib import sha256
from pathlib import Path

from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lancedb import LanceDb

from devpilot_engine.analysis.embedding import get_embedder
from devpilot_engine.analysis.knowledge import ProjectKnowledge
from devpilot_engine.analysis.scope import digest
from devpilot_engine.storage.database import database, migrate


class RuntimeKnowledge(ProjectKnowledge):
    def __init__(self, record, tenant_id, project_id):
        self.tenant_id, self.resource_project_id = tenant_id, project_id
        self.selected = {}
        self.record = record
        super().__init__(
            Path(record["docs"]),
            Path(record["vectors"]),
            project_id=digest([tenant_id, project_id]),
        )

    def _load_db_hash_snapshot(self):
        with database() as connection, connection.cursor() as cursor:
            if self.record.get("resource_managed"):
                cursor.execute(
                    "SELECT filename AS source, content_hash FROM m4_document_version WHERE tenant_id=%s AND project_id=%s AND config_version=%s",
                    (
                        self.tenant_id,
                        self.resource_project_id,
                        self.record["config_version"],
                    ),
                )
            else:
                cursor.execute(
                    "SELECT source, content_hash FROM m3_document WHERE tenant_id=%s AND project_id=%s AND enabled",
                    (self.tenant_id, self.resource_project_id),
                )
            return {row["source"]: row["content_hash"] for row in cursor.fetchall()}

    def _current(self, entry):
        if not super()._current(entry):
            return False
        snapshot = getattr(self, "_db_hash_snapshot", None)
        if snapshot is not None:
            return snapshot.get(entry["source"]) == entry["content_hash"]
        with database() as connection, connection.cursor() as cursor:
            if self.record.get("resource_managed"):
                cursor.execute(
                    "SELECT content_hash FROM m4_document_version WHERE tenant_id=%s AND project_id=%s AND config_version=%s AND filename=%s",
                    (
                        self.tenant_id,
                        self.resource_project_id,
                        self.record["config_version"],
                        entry["source"],
                    ),
                )
                row = cursor.fetchone()
                return row is not None and row["content_hash"] == entry["content_hash"]
            cursor.execute(
                "SELECT content_hash FROM m3_document WHERE tenant_id=%s AND project_id=%s AND source=%s AND enabled",
                (self.tenant_id, self.resource_project_id, entry["source"]),
            )
            row = cursor.fetchone()
            return row is not None and row["content_hash"] == entry["content_hash"]

    def search(self, query):
        self.validate_current()
        self._db_hash_snapshot = self._load_db_hash_snapshot()
        try:
            found = super().search(query)
        finally:
            self._db_hash_snapshot = None
        for item in found:
            self.selected[item["source"]] = item
        return found

    def validate_current(self):
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT knowledge_version FROM m3_runtime WHERE tenant_id=%s AND project_id=%s AND config_version=%s AND enabled",
                (
                    self.tenant_id,
                    self.resource_project_id,
                    self.record["config_version"],
                ),
            )
            row = cursor.fetchone()
            if (
                row is None
                or row["knowledge_version"] != self.record["knowledge_version"]
            ):
                raise ValueError("RUNTIME_VERSION_REVOKED")
        if any(not self._current(entry) for entry in list(self.selected.values())):
            raise ValueError("EVIDENCE_REVOKED_OR_CHANGED")


def resolve(command):
    payload = command["payload"]
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT * FROM m3_runtime WHERE tenant_id=%s AND project_id=%s AND config_version=%s AND enabled",
            (
                command["tenant_id"],
                command["project_id"],
                payload["project_config_version"],
            ),
        )
        row = cursor.fetchone()
    if row is None or row["knowledge_version"] != payload["knowledge_version"]:
        raise ValueError("UNREGISTERED_RUNTIME")
    record = json.loads(row["settings_json"])
    root = Path(os.environ.get("DEVPILOT_DATA_ROOT", "/var/lib/devpilot")).resolve()
    scoped_root = root / digest([command["tenant_id"], command["project_id"]])
    for field in ("workspace", "docs", "vectors"):
        path = Path(record[field]).resolve()
        if not path.is_relative_to(scoped_root) or not path.is_dir():
            raise ValueError("INVALID_REGISTERED_RESOURCE")
    record.update(
        config_version=row["config_version"], knowledge_version=row["knowledge_version"]
    )
    return record


def provision(tenant, project, version, source):
    migrate()
    root = Path(os.environ.get("DEVPILOT_DATA_ROOT", "/var/lib/devpilot")) / digest(
        [tenant, project]
    )
    workspace, docs = root / "workspace", root / "documents"
    workspace.mkdir(parents=True, exist_ok=True)
    docs.mkdir(parents=True, exist_ok=True)
    document = source.read_text(encoding="utf-8")
    (docs / "PROJECT_OVERVIEW.md").write_text(document, encoding="utf-8")
    fixture = {
        "mode": "mock",
        "commits": [],
        "issues": [
            {
                "id": 1,
                "title": "M3 simulated repository issue",
                "state": "open",
                "severity": 1,
                "source": "mock:issue:1",
            }
        ],
    }
    (workspace / "repo.json").write_text(json.dumps(fixture), encoding="utf-8")
    (workspace / "README.md").write_text(
        "M3 read-only local workspace fixture\n", encoding="utf-8"
    )
    generation = "index-" + str(uuid.uuid4())
    vectors = root / "generations" / generation
    vectors.mkdir(parents=True)
    embedder = get_embedder()
    content_hash = sha256(document.encode()).hexdigest()
    project_scope = digest([tenant, project])
    entry = {
        "source": "PROJECT_OVERVIEW.md",
        "content": document,
        "project_id": project_scope,
        "content_hash": content_hash,
        "evidence_id": f"knowledge:{project_scope}:PROJECT_OVERVIEW.md:{content_hash[:12]}",
    }
    from devpilot_engine.analysis.milvus_store import get_milvus_store, vector_backend

    backend = vector_backend()
    if backend == "milvus":
        get_milvus_store().sync_documents(
            project_scope, [entry], embedder.get_embedding
        )
    else:
        db = LanceDb(uri=str(vectors), table_name="project_docs", embedder=embedder)
        knowledge = Knowledge(vector_db=db)
        knowledge.insert(
            name=entry["source"],
            text_content=document,
            metadata={key: value for key, value in entry.items() if key != "content"},
        )
        if not db.name_exists(entry["source"]):
            raise RuntimeError("Index read-back failed")
    (vectors / "project-documents.json").write_text(
        json.dumps([entry]), encoding="utf-8"
    )
    (vectors / ".index-state.json").write_text(
        json.dumps({"status": "ready", "job_id": generation, "backend": backend}),
        encoding="utf-8",
    )
    (vectors / ".published").write_text(generation)
    record = {
        "workspace": str(workspace),
        "docs": str(docs),
        "vectors": str(vectors),
        "github_repository": "",
        "repository_ref": None,
    }
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO m3_runtime VALUES (%s,%s,%s,%s,%s,true)",
            (tenant, project, version, generation, json.dumps(record)),
        )
        cursor.execute(
            "INSERT INTO m3_document VALUES (%s,%s,%s,%s,true) ON DUPLICATE KEY UPDATE content_hash=VALUES(content_hash),enabled=true",
            (tenant, project, entry["source"], content_hash),
        )
        connection.commit()
    return {
        "tenant_id": tenant,
        "project_id": project,
        "config_version": version,
        "knowledge_version": generation,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(provision(args.tenant, args.project, args.version, args.source)))


if __name__ == "__main__":
    main()
