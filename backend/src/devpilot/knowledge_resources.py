"""Project-scoped text documents and persistent local indexing outcomes."""

import json
import ntpath
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException
from filelock import Timeout

from devpilot.auth.policy import Policy
from devpilot.auth.service import AuthService
from devpilot.knowledge import ProjectKnowledge
from devpilot.knowledge_control import (
    KnowledgeUnavailable,
    knowledge_lock,
    mark_index_stale,
    read_index_state,
    write_index_state,
)
from devpilot.mcp_server import WorkspaceFiles
from devpilot.observability import redact
from devpilot.projects import ProjectRegistry


class KnowledgeResources:
    def __init__(self, settings):
        self.settings = settings
        self.registry = ProjectRegistry(settings)
        self.auth = AuthService(settings.db_file)
        self.policy = Policy(self.auth)
        self.secrets = tuple(
            value.get_secret_value()
            for value in (
                settings.model_api_key,
                settings.github_token,
                settings.github_write_token,
            )
        )
        with self.auth.connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_knowledge_jobs (
                job_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,actor_id TEXT NOT NULL,
                status TEXT NOT NULL,started_at REAL NOT NULL,finished_at REAL,
                document_count INTEGER NOT NULL,error_code TEXT,snapshot TEXT NOT NULL)""")

    def _project(self, principal, project_id, permission):
        self.policy.authorize(principal, project_id, permission)
        try:
            return self.registry.get(project_id)
        except ValueError:
            raise HTTPException(404, "Project not found") from None

    @contextmanager
    def _scope(self, principal, project_id, permission):
        project = self._project(principal, project_id, permission)
        try:
            with knowledge_lock(project.vector_dir):
                self._recover(project)
                yield project
                self.policy.authorize(principal, project_id, permission)
        except Timeout:
            raise HTTPException(
                409, "Knowledge operation in progress", headers={"Retry-After": "1"}
            ) from None

    def _latest_job(self, project_id):
        with self.auth.connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM dp_knowledge_jobs WHERE project_id=? ORDER BY started_at DESC,job_id DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        if row is None:
            return None
        return {key: row[key] for key in row.keys() if key != "snapshot"}

    def _finish_job(self, job_id, status, count=0, error=None):
        with self.auth.connect() as conn:
            conn.execute(
                "UPDATE dp_knowledge_jobs SET status=?,finished_at=?,document_count=?,error_code=? WHERE job_id=?",
                (status, time.time(), count, error, job_id),
            )

    def _recover(self, project):
        job = self._latest_job(project.project_id)
        state = read_index_state(project.vector_dir)
        if not job or job["status"] != "running":
            if state["status"] == "indexing":
                write_index_state(
                    project.vector_dir,
                    {**state, "status": "failed", "error_code": "index_interrupted"},
                )
            return
        if state.get("job_id") == job["job_id"] and state["status"] == "ready":
            self._finish_job(job["job_id"], "succeeded", state.get("document_count", 0))
        else:
            self._finish_job(job["job_id"], "interrupted", error="index_interrupted")
            if state["status"] not in {"ready", "failed"}:
                write_index_state(
                    project.vector_dir,
                    {**state, "status": "failed", "error_code": "index_interrupted"},
                )

    def _inventory(self, project):
        state = read_index_state(project.vector_dir)
        try:
            catalog = json.loads(
                (project.vector_dir / "project-documents.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            catalog = []
        indexed = (
            {
                entry.get("source"): entry.get("content_hash")
                for entry in catalog
                if isinstance(entry, dict) and entry.get("project_id") == project.project_id
            }
            if isinstance(catalog, list)
            else {}
        )
        records = []
        files = WorkspaceFiles(project.knowledge_dir)
        for name in files.iter_files(extensions={".md", ".txt"}, limit=201):
            data = files.read_project_file(name)
            if "content" not in data:
                continue
            path = project.knowledge_dir / name
            digest = sha256(data["content"].encode("utf-8")).hexdigest()
            status = (
                "index_failed"
                if state["status"] == "failed"
                else "indexed"
                if indexed.get(name) == digest
                else "unindexed"
            )
            records.append(
                {
                    "id": sha256(json.dumps([project.project_id, name]).encode()).hexdigest(),
                    "project_id": project.project_id,
                    "filename": name,
                    "content_hash": digest,
                    "size_bytes": path.stat().st_size,
                    "updated_at": path.stat().st_mtime,
                    "status": status,
                }
            )
        if len(records) > 200:
            raise HTTPException(409, "Project document limit exceeded; reduce to 200 files")
        return sorted(records, key=lambda item: (item["updated_at"], item["id"]), reverse=True)

    def _document(self, project, document_id):
        record = next(
            (item for item in self._inventory(project) if item["id"] == document_id), None
        )
        if record is None:
            raise HTTPException(404, "Document not found")
        return record

    def documents(self, principal, project_id, *, q=None, limit=20, offset=0):
        with self._scope(principal, project_id, "knowledge.read") as project:
            query = (q or "").strip().casefold()
            items = [
                item for item in self._inventory(project) if query in item["filename"].casefold()
            ]
            result = {
                "documents": items[offset : offset + limit],
                "total": len(items),
                "limit": limit,
                "offset": offset,
                "index_status": read_index_state(project.vector_dir)["status"],
            }
        return result

    @staticmethod
    def _filename(name):
        if (
            not name
            or len(name) > 128
            or name.startswith(".")
            or name.endswith((".", " "))
            or re.search(r'[\x00-\x1f<>:"/\\|?*]', name)
            or ntpath.isreserved(name)
            or not name.casefold().endswith((".md", ".txt"))
        ):
            raise HTTPException(400, "Invalid document filename")
        try:
            if len(name.encode("utf-8")) > 240:
                raise HTTPException(400, "Invalid document filename")
        except UnicodeError:
            raise HTTPException(400, "Invalid UTF-8 filename") from None

    def upload(self, principal, project_id, filename, content):
        with self._scope(principal, project_id, "knowledge.write") as project:
            self._filename(filename)
            try:
                raw = content.encode("utf-8")
            except UnicodeError:
                raise HTTPException(400, "Document must be UTF-8 text") from None
            if len(raw) > 65536:
                raise HTTPException(413, "Document exceeds 64 KiB")
            if not content.strip() or "\x00" in content:
                raise HTTPException(400, "Document must contain nonempty text")
            if any(secret and secret in filename + content for secret in self.secrets):
                raise HTTPException(400, "Document contains a configured credential")
            if len(self._inventory(project)) >= 200:
                raise HTTPException(409, "Project document limit reached")
            project.knowledge_dir.mkdir(parents=True, exist_ok=True)
            path = project.knowledge_dir / filename
            self.policy.authorize(principal, project_id, "knowledge.write")
            try:
                with path.open("xb") as stream:
                    try:
                        mark_index_stale(project.vector_dir)
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    except BaseException:
                        stream.close()
                        path.unlink(missing_ok=True)
                        raise
            except FileExistsError:
                raise HTTPException(409, "Document filename already exists") from None
            result = next(item for item in self._inventory(project) if item["filename"] == filename)
        return result

    def delete(self, principal, project_id, document_id):
        with self._scope(principal, project_id, "knowledge.write") as project:
            item = self._document(project, document_id)
            self.policy.authorize(principal, project_id, "knowledge.write")
            mark_index_stale(project.vector_dir)
            (project.knowledge_dir / item["filename"]).unlink()
            result = {
                "deleted": True,
                "document_id": document_id,
                "index_status": read_index_state(project.vector_dir)["status"],
            }
        return result

    def _knowledge(self, project):
        return ProjectKnowledge(
            project.knowledge_dir,
            project.vector_dir,
            self.settings.embedding_model,
            self.settings.embedding_dimensions,
            self.settings.retrieval_min_score,
            project_id=project.project_id,
        )

    def reindex(self, principal, project_id, document_id=None):
        with self._scope(principal, project_id, "knowledge.write") as project:
            if document_id:
                self._document(project, document_id)
            snapshot = self._inventory(project)
            job_id = str(uuid4())
            with self.auth.connect() as conn:
                conn.execute(
                    "INSERT INTO dp_knowledge_jobs VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        job_id,
                        project_id,
                        principal.user_id,
                        "running",
                        time.time(),
                        None,
                        0,
                        None,
                        json.dumps(snapshot, ensure_ascii=False),
                    ),
                )
            try:
                count = self._knowledge(project).reindex(
                    authorize=lambda: self.policy.authorize(
                        principal, project_id, "knowledge.write"
                    ),
                    job_id=job_id,
                )
                self._finish_job(job_id, "succeeded", count)
            except Exception:
                self._finish_job(job_id, "failed", error="index_failed")
                write_index_state(
                    project.vector_dir,
                    {"status": "failed", "job_id": job_id, "error_code": "index_failed"},
                )
                # Preserve current authentication/role failures without exposing SDK exceptions.
                self.policy.authorize(principal, project_id, "knowledge.write")
                raise HTTPException(503, "Indexing failed; inspect index status") from None
            result = {"index_status": "ready", "job": self._latest_job(project_id)}
        return result

    def index_status(self, principal, project_id):
        project = self._project(principal, project_id, "knowledge.read")
        try:
            with knowledge_lock(project.vector_dir):
                self._recover(project)
        except Timeout:
            pass
        state = read_index_state(project.vector_dir)
        result = {
            "project_id": project_id,
            "index_status": state["status"],
            "job": self._latest_job(project_id),
        }
        self.policy.authorize(principal, project_id, "knowledge.read")
        return result

    def search(self, principal, project_id, query, limit=5):
        if not query.strip():
            raise HTTPException(422, "Search query must not be blank")
        with self._scope(principal, project_id, "knowledge.read") as project:
            try:
                hits = self._knowledge(project).search(query)
            except KnowledgeUnavailable:
                raise HTTPException(503, "Project index is unavailable; rebuild required") from None
            results = []
            for item in hits[:limit]:
                content = redact(item["content"], self.secrets)
                results.append(
                    {**item, "content": content[:2000], "truncated": len(content) > 2000}
                )
            result = {
                "project_id": project_id,
                "results": results,
                "index_status": read_index_state(project.vector_dir)["status"],
            }
        return result
