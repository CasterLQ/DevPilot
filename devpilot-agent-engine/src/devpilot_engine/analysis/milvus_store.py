"""Milvus v3 REST v2 incremental vector store scoped by tenant+project."""

from __future__ import annotations

import os
from dataclasses import dataclass
from threading import RLock
from typing import Callable, Sequence

import httpx

from devpilot_engine.analysis.chunking import chunk_document

DEFAULT_MILVUS_DB = "devpilot"
DEFAULT_MILVUS_COLLECTION = "devpilot_knowledge_chunks"
MAX_MILVUS_CONTENT_BYTES = 15500
UPSERT_BATCH_SIZE = 32


def milvus_uri() -> str:
    return os.getenv("DEVPILOT_MILVUS_URI", "").strip().rstrip("/")


def milvus_db_name() -> str:
    return os.getenv("DEVPILOT_MILVUS_DB", DEFAULT_MILVUS_DB).strip() or DEFAULT_MILVUS_DB


def milvus_collection_name() -> str:
    return (
        os.getenv("DEVPILOT_MILVUS_COLLECTION", DEFAULT_MILVUS_COLLECTION).strip()
        or DEFAULT_MILVUS_COLLECTION
    )


def milvus_token() -> str:
    return os.getenv("DEVPILOT_MILVUS_TOKEN", "").strip()


def vector_backend() -> str:
    explicit = os.getenv("DEVPILOT_VECTOR_BACKEND", "").strip().lower()
    if explicit in {"milvus", "lancedb"}:
        return explicit
    return "milvus" if milvus_uri() else "lancedb"


def _escape_filter_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _truncate_utf8(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    return raw[:max_bytes].decode("utf-8", errors="ignore")


@dataclass(frozen=True)
class SyncStats:
    embedded_docs: int
    skipped_docs: int
    deleted_docs: int
    upserted_chunks: int


class MilvusError(RuntimeError):
    """Raised when Milvus REST v2 returns a non-zero error code or transport failure."""


class MilvusVectorStore:
    """Incremental, tenant-scoped Milvus REST v2 vector store."""

    def __init__(
        self,
        uri: str | None = None,
        db_name: str | None = None,
        collection_name: str | None = None,
        dimensions: int = 384,
        token: str | None = None,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.uri = (uri if uri is not None else milvus_uri()).rstrip("/")
        if not self.uri:
            raise ValueError("DEVPILOT_MILVUS_URI is required for MilvusVectorStore")
        self.db_name = db_name or milvus_db_name()
        self.collection_name = collection_name or milvus_collection_name()
        self.dimensions = dimensions
        self.token = token if token is not None else milvus_token()
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        self._client = httpx.Client(
            base_url=self.uri,
            headers=headers,
            timeout=timeout,
            transport=transport,
        )
        self._ready = False
        self._lock = RLock()

    def close(self) -> None:
        self._client.close()

    def _post(self, path: str, payload: dict) -> dict:
        try:
            response = self._client.post(path, json=payload)
            response.raise_for_status()
            body = response.json()
        except Exception as exc:
            raise MilvusError(f"Milvus request {path} failed: {exc}") from exc
        if body.get("code", -1) != 0:
            raise MilvusError(
                f"Milvus {path} returned code={body.get('code')}: {body.get('message', '')}"
            )
        return body

    def health_check(self) -> bool:
        self._post("/v2/vectordb/databases/list", {})
        return True

    def ensure_collection(self) -> None:
        with self._lock:
            if self._ready:
                return
            dbs = self._post("/v2/vectordb/databases/list", {}).get("data") or []
            if self.db_name not in dbs:
                self._post("/v2/vectordb/databases/create", {"dbName": self.db_name})
            colls = (
                self._post(
                    "/v2/vectordb/collections/list", {"dbName": self.db_name}
                ).get("data")
                or []
            )
            if self.collection_name not in colls:
                self._post(
                    "/v2/vectordb/collections/create",
                    {
                        "dbName": self.db_name,
                        "collectionName": self.collection_name,
                        "schema": {
                            "autoId": False,
                            "enableDynamicField": False,
                            "fields": [
                                {
                                    "fieldName": "chunk_id",
                                    "dataType": "VarChar",
                                    "isPrimary": True,
                                    "elementTypeParams": {"max_length": "64"},
                                },
                                {
                                    "fieldName": "project_scope",
                                    "dataType": "VarChar",
                                    "elementTypeParams": {"max_length": "128"},
                                },
                                {
                                    "fieldName": "source",
                                    "dataType": "VarChar",
                                    "elementTypeParams": {"max_length": "256"},
                                },
                                {
                                    "fieldName": "content_hash",
                                    "dataType": "VarChar",
                                    "elementTypeParams": {"max_length": "64"},
                                },
                                {"fieldName": "chunk_index", "dataType": "Int64"},
                                {
                                    "fieldName": "section_path",
                                    "dataType": "VarChar",
                                    "elementTypeParams": {"max_length": "512"},
                                },
                                {
                                    "fieldName": "evidence_id",
                                    "dataType": "VarChar",
                                    "elementTypeParams": {"max_length": "512"},
                                },
                                {
                                    "fieldName": "content",
                                    "dataType": "VarChar",
                                    "elementTypeParams": {"max_length": "16384"},
                                },
                                {
                                    "fieldName": "embedding",
                                    "dataType": "FloatVector",
                                    "elementTypeParams": {"dim": str(self.dimensions)},
                                },
                            ],
                        },
                        "indexParams": [
                            {
                                "fieldName": "embedding",
                                "indexName": "idx_embedding",
                                "metricType": "COSINE",
                                "indexType": "AUTOINDEX",
                            }
                        ],
                    },
                )
            self._ready = True

    def existing_document_hashes(self, project_scope: str) -> dict[str, set[str]]:
        """Query currently indexed (source -> {content_hash}) for incremental diffing."""
        self.ensure_collection()
        escaped = _escape_filter_string(project_scope)
        found: dict[str, set[str]] = {}
        offset = 0
        page_size = 500
        while True:
            body = self._post(
                "/v2/vectordb/entities/query",
                {
                    "dbName": self.db_name,
                    "collectionName": self.collection_name,
                    "filter": f'project_scope == "{escaped}"',
                    "outputFields": ["source", "content_hash"],
                    "limit": page_size,
                    "offset": offset,
                    "consistencyLevel": "Strong",
                },
            )
            rows = body.get("data") or []
            for row in rows:
                src = row.get("source")
                h = row.get("content_hash")
                if isinstance(src, str) and isinstance(h, str):
                    found.setdefault(src, set()).add(h)
            if len(rows) < page_size:
                break
            offset += page_size
        return found

    def delete_document(self, project_scope: str, source: str) -> int:
        self.ensure_collection()
        scope_esc = _escape_filter_string(project_scope)
        src_esc = _escape_filter_string(source)
        body = self._post(
            "/v2/vectordb/entities/delete",
            {
                "dbName": self.db_name,
                "collectionName": self.collection_name,
                "filter": f'project_scope == "{scope_esc}" && source == "{src_esc}"',
            },
        )
        return int((body.get("data") or {}).get("deleteCount", 0))

    def delete_project(self, project_scope: str) -> int:
        self.ensure_collection()
        scope_esc = _escape_filter_string(project_scope)
        body = self._post(
            "/v2/vectordb/entities/delete",
            {
                "dbName": self.db_name,
                "collectionName": self.collection_name,
                "filter": f'project_scope == "{scope_esc}"',
            },
        )
        return int((body.get("data") or {}).get("deleteCount", 0))

    def sync_documents(
        self,
        project_scope: str,
        entries: Sequence[dict],
        embed_fn: Callable[[str], Sequence[float]],
        *,
        force_reindex: bool = False,
        max_chunk_chars: int = 1600,
        overlap_chars: int = 200,
    ) -> SyncStats:
        """Incrementally synchronize a project's documents into Milvus.

        Unchanged (source, content_hash) documents are skipped without re-embedding.
        Deleted or updated documents have stale chunks removed before new chunks are upserted.
        """
        self.ensure_collection()
        existing = self.existing_document_hashes(project_scope)
        desired = {entry["source"]: entry for entry in entries}

        deleted_docs = 0
        for old_source in list(existing.keys()):
            if old_source not in desired:
                self.delete_document(project_scope, old_source)
                deleted_docs += 1

        embedded_docs = 0
        skipped_docs = 0
        upserted_chunks = 0

        for source, entry in desired.items():
            content_hash = entry["content_hash"]
            old_hashes = existing.get(source, set())
            if not force_reindex and old_hashes == {content_hash}:
                skipped_docs += 1
                continue

            if old_hashes:
                self.delete_document(project_scope, source)

            chunks = chunk_document(
                project_scope=project_scope,
                source=source,
                content=entry["content"],
                content_hash=content_hash,
                max_chars=max_chunk_chars,
                overlap_chars=overlap_chars,
            )
            if not chunks:
                continue

            rows = []
            for chunk in chunks:
                embedding_input = (
                    f"{chunk.section_path}\n{chunk.content}"
                    if chunk.section_path and chunk.section_path != "root"
                    else chunk.content
                )
                vector = [float(x) for x in embed_fn(embedding_input)]
                rows.append(
                    {
                        "chunk_id": chunk.chunk_id,
                        "project_scope": project_scope,
                        "source": source,
                        "content_hash": content_hash,
                        "chunk_index": chunk.chunk_index,
                        "section_path": _truncate_utf8(chunk.section_path, 500),
                        "evidence_id": _truncate_utf8(entry["evidence_id"], 500),
                        "content": _truncate_utf8(chunk.content, MAX_MILVUS_CONTENT_BYTES),
                        "embedding": vector,
                    }
                )

            for i in range(0, len(rows), UPSERT_BATCH_SIZE):
                self._post(
                    "/v2/vectordb/entities/upsert",
                    {
                        "dbName": self.db_name,
                        "collectionName": self.collection_name,
                        "data": rows[i : i + UPSERT_BATCH_SIZE],
                    },
                )
            embedded_docs += 1
            upserted_chunks += len(rows)

        return SyncStats(
            embedded_docs=embedded_docs,
            skipped_docs=skipped_docs,
            deleted_docs=deleted_docs,
            upserted_chunks=upserted_chunks,
        )

    def search(
        self,
        project_scope: str,
        query_vector: Sequence[float],
        limit: int = 20,
    ) -> list[dict]:
        """Dense cosine search strictly filtered to one tenant+project scope."""
        self.ensure_collection()
        scope_esc = _escape_filter_string(project_scope)
        body = self._post(
            "/v2/vectordb/entities/search",
            {
                "dbName": self.db_name,
                "collectionName": self.collection_name,
                "data": [[float(x) for x in query_vector]],
                "annsField": "embedding",
                "limit": limit,
                "filter": f'project_scope == "{scope_esc}"',
                "outputFields": [
                    "chunk_id",
                    "source",
                    "content_hash",
                    "chunk_index",
                    "section_path",
                    "evidence_id",
                    "content",
                ],
                "searchParams": {"metricType": "COSINE"},
                "consistencyLevel": "Strong",
            },
        )
        rows = body.get("data") or []
        results: list[dict] = []
        for row in rows:
            results.append(
                {
                    "chunk_id": row.get("chunk_id", ""),
                    "source": row.get("source", ""),
                    "content_hash": row.get("content_hash", ""),
                    "chunk_index": row.get("chunk_index", 0),
                    "section_path": row.get("section_path", "root"),
                    "evidence_id": row.get("evidence_id", ""),
                    "content": row.get("content", ""),
                    "score": float(row.get("distance", 0.0)),
                }
            )
        return results


_store_lock = RLock()
_shared_store: MilvusVectorStore | None = None


def get_milvus_store(dimensions: int = 384) -> MilvusVectorStore:
    global _shared_store
    with _store_lock:
        uri = milvus_uri()
        db = milvus_db_name()
        coll = milvus_collection_name()
        if (
            _shared_store is None
            or _shared_store.uri != uri
            or _shared_store.db_name != db
            or _shared_store.collection_name != coll
            or _shared_store.dimensions != dimensions
        ):
            if _shared_store is not None:
                _shared_store.close()
            _shared_store = MilvusVectorStore(
                uri=uri,
                db_name=db,
                collection_name=coll,
                dimensions=dimensions,
            )
        return _shared_store
