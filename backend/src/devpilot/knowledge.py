import json
import math
import re
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import numpy as np
from agno.knowledge.embedder.fastembed import FastEmbedEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lancedb import LanceDb
from filelock import Timeout

from devpilot.knowledge_control import (
    KnowledgeUnavailable,
    knowledge_lock,
    read_index_state,
    write_index_state,
)


class ProjectKnowledge:
    def __init__(
        self,
        docs: Path,
        vectors: Path,
        model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        dimensions: int = 384,
        min_score: float = 0.25,
        project_id: str = "default",
    ):
        self.docs = docs.resolve()
        self.project_id = project_id
        self.min_score = min_score
        self.vectors = Path(vectors).resolve()
        self.lock = knowledge_lock(self.vectors)
        self.embedder = FastEmbedEmbedder(id=model, dimensions=dimensions)
        self.db = None
        self.knowledge = None
        self._generation = None
        self.catalog_path = Path(vectors) / "project-documents.json"
        try:
            with self.lock:
                self._open_index()
        except Timeout:
            # App construction stays available while a separate indexer owns the table.
            # Actual operations acquire the lock and open the current generation.
            pass

    def _open_index(self):
        self.db = LanceDb(uri=str(self.vectors), table_name="project_docs", embedder=self.embedder)
        self.knowledge = Knowledge(vector_db=self.db)
        self._generation = read_index_state(self.vectors).get("job_id")

    def reindex(self, *, authorize=None, job_id=None) -> int:
        with self.lock:
            if authorize:
                authorize()
            if self.db is None:
                self._open_index()
            state = {
                "status": "indexing",
                "project_id": self.project_id,
                "job_id": job_id or str(uuid4()),
            }
            write_index_state(self.vectors, state)
            try:
                count = self._reindex(authorize)
                write_index_state(
                    self.vectors, {**state, "status": "ready", "document_count": count}
                )
                self._generation = state["job_id"]
                return count
            except BaseException:
                write_index_state(
                    self.vectors, {**state, "status": "failed", "error_code": "index_failed"}
                )
                raise

    def _reindex(self, authorize=None) -> int:
        # Dedicated local table only: removes deleted files and old chunks together.
        self.db.drop()
        self.db.create()
        count = 0
        catalog = []
        from devpilot.mcp_server import WorkspaceFiles

        for name in WorkspaceFiles(self.docs).iter_files(extensions={".md", ".txt"}):
            if authorize:
                authorize()
            path = self.docs / name
            if (
                path.is_symlink()
                or not path.is_file()
                or path.suffix.lower() not in {".md", ".txt"}
            ):
                continue
            if not path.resolve().is_relative_to(self.docs) or path.stat().st_size > 65536:
                continue
            name = path.relative_to(self.docs).as_posix()
            content = path.read_text(encoding="utf-8")
            content_hash = sha256(content.encode()).hexdigest()
            self.knowledge.insert(
                name=name,
                text_content=content,
                metadata={
                    "source": name,
                    "project_id": self.project_id,
                    "content_hash": content_hash,
                    "evidence_id": f"knowledge:{self.project_id}:{name}:{content_hash[:12]}",
                    "updated_at": path.stat().st_mtime,
                },
            )
            if not self.db.name_exists(name):
                raise KnowledgeUnavailable("Index persistence verification failed")
            catalog.append(
                {
                    "source": name,
                    "content": content,
                    "project_id": self.project_id,
                    "content_hash": content_hash,
                    "evidence_id": f"knowledge:{self.project_id}:{name}:{content_hash[:12]}",
                }
            )
            count += 1
        self.catalog_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.catalog_path.with_name(
            self.catalog_path.name + "." + str(uuid4()) + ".tmp"
        )
        temporary.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.catalog_path)
        return count

    @staticmethod
    def _terms(text):
        terms = set(re.findall(r"[a-z][a-z0-9_]{1,}", text.casefold()))
        for phrase in re.findall(r"[\u4e00-\u9fff]+", text):
            terms.update(phrase[i : i + 2] for i in range(len(phrase) - 1))
        return terms

    def _current(self, entry):
        from devpilot.mcp_server import WorkspaceFiles

        if entry.get("project_id") != self.project_id or not isinstance(entry.get("source"), str):
            return False
        data = WorkspaceFiles(self.docs).read_project_file(entry["source"])
        return "content" in data and sha256(data["content"].encode()).hexdigest() == entry.get(
            "content_hash"
        )

    def search(self, query: str) -> list[dict]:
        with self.lock:
            state = read_index_state(self.vectors)
            if state["status"] in {"failed", "indexing"}:
                raise KnowledgeUnavailable("Project index is unavailable; rebuild required")
            if self.db is None or state.get("job_id") != self._generation:
                self._open_index()
            return self._search(query)

    def _search(self, query: str) -> list[dict]:
        if not query.strip() or not self.db.exists():
            return []
        docs = self.knowledge.search(query, max_results=20)
        query_vector = np.array(self.embedder.get_embedding(query))
        results = {}
        for doc in docs:
            if doc.meta_data.get("project_id", "default") != self.project_id:
                continue
            vector = np.array(self.embedder.get_embedding(doc.content))
            score = float(
                np.dot(query_vector, vector)
                / max(np.linalg.norm(query_vector) * np.linalg.norm(vector), 1e-12)
            )
            if score >= self.min_score:
                entry = {
                    "source": doc.meta_data.get("source", doc.name),
                    "content": doc.content,
                    "score": round(score, 4),
                    "project_id": self.project_id,
                    "content_hash": doc.meta_data.get(
                        "content_hash", sha256(doc.content.encode()).hexdigest()
                    ),
                    "evidence_id": doc.meta_data.get(
                        "evidence_id", f"knowledge:{self.project_id}:{doc.name}"
                    ),
                }
                if self._current(entry):
                    results[entry["source"]] = entry
        try:
            catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            catalog = []
        if not isinstance(catalog, list):
            catalog = []
        catalog = [
            e
            for e in catalog
            if isinstance(e, dict)
            and isinstance(e.get("content"), str)
            and sha256(e["content"].encode()).hexdigest() == e.get("content_hash")
            and self._current(e)
        ]
        query_terms = self._terms(query)
        term_sets = [self._terms(e.get("content", "")) for e in catalog]
        weights = {
            term: 1 + math.log((len(catalog) + 1) / (1 + sum(term in terms for terms in term_sets)))
            for term in query_terms
        }
        lexical = {}
        for entry, terms in zip(catalog, term_sets):
            overlap = query_terms & terms
            if overlap:
                signal = sum(weights[t] for t in overlap)
                coverage = signal / max(1, sum(weights.values()))
                # Rare matching terms carry information even when the query has
                # unrelated modifiers. Saturation keeps a single generic match
                # below the default relevance threshold; exact queries retain 1.
                score = max(coverage, signal / (signal + 4))
                if score >= self.min_score:
                    lexical[entry["source"]] = score
                    results.setdefault(entry["source"], {**entry, "score": round(score, 4)})
        # Sparse matches supplement dense omissions; scores keep their provenance.
        for entry in results.values():
            entry["lexical_score"] = round(lexical.get(entry["source"], 0), 4)
            entry["retrieval_method"] = "dense+lexical" if entry["source"] in lexical else "dense"
        ordered = sorted(
            results.values(),
            key=lambda e: (-(e["score"] + 0.3 * lexical.get(e["source"], 0)), e["source"]),
        )
        return ordered[:5]
