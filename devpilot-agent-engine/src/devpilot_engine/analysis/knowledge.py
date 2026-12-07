import json
import math
import re
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path

import numpy as np
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lancedb import LanceDb
from filelock import Timeout

from devpilot_engine.analysis.embedding import get_embedder
from devpilot_engine.analysis.knowledge_control import (
    KnowledgeUnavailable,
    read_index_state,
)
from devpilot_engine.knowledge_limits import MAX_DOCUMENT_BYTES, MAX_EVIDENCE_CHARS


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
        self.lock = nullcontext()
        if not (self.vectors / ".published").is_file():
            raise KnowledgeUnavailable("A published immutable generation is required")
        self.embedder = get_embedder(model, dimensions)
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
        self.db = LanceDb(
            uri=str(self.vectors), table_name="project_docs", embedder=self.embedder
        )
        self.knowledge = Knowledge(vector_db=self.db)
        self._generation = read_index_state(self.vectors).get("job_id")

    @staticmethod
    def _terms(text):
        terms = set(re.findall(r"[a-z][a-z0-9_]{1,}", text.casefold()))
        for phrase in re.findall(r"[\u4e00-\u9fff]+", text):
            terms.update(phrase[i : i + 2] for i in range(len(phrase) - 1))
        return terms

    def _current(self, entry):
        from devpilot_engine.analysis.mcp_server import WorkspaceFiles

        if entry.get("project_id") != self.project_id or not isinstance(
            entry.get("source"), str
        ):
            return False
        try:
            path = WorkspaceFiles(self.docs, max_bytes=MAX_DOCUMENT_BYTES)._path(
                entry["source"]
            )
            raw = path.read_bytes()
            raw.decode("utf-8")
            return sha256(raw).hexdigest() == entry.get("content_hash")
        except (ValueError, OSError, UnicodeError):
            return False

    def search(self, query: str) -> list[dict]:
        with self.lock:
            state = read_index_state(self.vectors)
            if state["status"] in {"failed", "indexing"}:
                raise KnowledgeUnavailable(
                    "Project index is unavailable; rebuild required"
                )
            if self.db is None or state.get("job_id") != self._generation:
                self._open_index()
            return self._search(query)

    @staticmethod
    def _excerpt(content, query):
        if len(content) <= MAX_EVIDENCE_CHARS:
            return content
        lowered = content.casefold()
        # Preserve original text (including whitespace) for quote verification.
        # Use original-string indices: casefold can change Unicode string length.
        match = re.search(re.escape(query.strip()), content, re.IGNORECASE)
        if match is None:
            for term in sorted(
                ProjectKnowledge._terms(query), key=lambda t: (-len(t), t)
            ):
                if term in lowered:
                    match = re.search(re.escape(term), content, re.IGNORECASE)
                    if match:
                        break
        position = match.start() if match else 0
        start = max(
            0,
            min(position - MAX_EVIDENCE_CHARS // 4, len(content) - MAX_EVIDENCE_CHARS),
        )
        return content[start : start + MAX_EVIDENCE_CHARS]

    def _search(self, query: str) -> list[dict]:
        if not query.strip() or not self.db.exists():
            return []
        docs = self.db.search(query, limit=20)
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
            term: 1
            + math.log(
                (len(catalog) + 1) / (1 + sum(term in terms for terms in term_sets))
            )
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
                    results.setdefault(
                        entry["source"], {**entry, "score": round(score, 4)}
                    )
                    # A dense hit can be a different chunk of this document.
                    # Include the matched lexical passage, not an unrelated chunk.
                    results[entry["source"]]["content"] = self._excerpt(
                        entry["content"], query
                    )
        # Sparse matches supplement dense omissions; scores keep their provenance.
        for entry in results.values():
            entry["lexical_score"] = round(lexical.get(entry["source"], 0), 4)
            entry["retrieval_method"] = (
                "dense+lexical" if entry["source"] in lexical else "dense"
            )
        ordered = sorted(
            results.values(),
            key=lambda e: (
                -(e["score"] + 0.3 * lexical.get(e["source"], 0)),
                e["source"],
            ),
        )
        return [
            {**entry, "content": self._excerpt(entry["content"], query)}
            for entry in ordered[:5]
        ]
