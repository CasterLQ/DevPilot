import json
import math
import re
from collections import Counter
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
from devpilot_engine.analysis.milvus_store import get_milvus_store, vector_backend
from devpilot_engine.analysis.reranker import get_reranker, reranker_enabled
from devpilot_engine.knowledge_limits import MAX_DOCUMENT_BYTES, MAX_EVIDENCE_CHARS

_RRF_K = 60
_BM25_K1 = 1.5
_BM25_B = 0.75


class ProjectKnowledge:
    def __init__(
        self,
        docs: Path,
        vectors: Path,
        model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        dimensions: int = 384,
        min_score: float = 0.25,
        project_id: str = "default",
        milvus_store=None,
        reranker=None,
    ):
        self.docs = docs.resolve()
        self.project_id = project_id
        self.min_score = min_score
        self.dimensions = dimensions
        self.vectors = Path(vectors).resolve()
        self.lock = nullcontext()
        if not (self.vectors / ".published").is_file():
            raise KnowledgeUnavailable("A published immutable generation is required")
        self.embedder = get_embedder(model, dimensions)
        self.db = None
        self.knowledge = None
        self.milvus = milvus_store
        self.reranker = reranker
        self._generation = None
        self.catalog_path = Path(vectors) / "project-documents.json"
        if self.milvus is None and vector_backend() == "milvus":
            self.milvus = get_milvus_store(dimensions=dimensions)
        if self.reranker is None and reranker_enabled():
            self.reranker = get_reranker()
        try:
            with self.lock:
                self._open_index()
        except Timeout:
            pass

    def _open_index(self):
        state = read_index_state(self.vectors)
        self._generation = state.get("job_id")
        if self.milvus is not None and state.get("backend") == "milvus":
            self.db = None
            self.knowledge = None
            return
        if self.milvus is None or (self.vectors / "project_docs.lance").exists():
            self.db = LanceDb(
                uri=str(self.vectors), table_name="project_docs", embedder=self.embedder
            )
            self.knowledge = Knowledge(vector_db=self.db)

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        tokens = re.findall(r"[a-z][a-z0-9_]{1,}", text.casefold())
        for phrase in re.findall(r"[\u4e00-\u9fff]+", text):
            if len(phrase) == 1:
                tokens.append(phrase)
            else:
                tokens.extend(phrase[i : i + 2] for i in range(len(phrase) - 1))
        return tokens

    @staticmethod
    def _terms(text: str) -> set[str]:
        return set(ProjectKnowledge._tokenize(text))

    def _current(self, entry):
        from devpilot_engine.analysis.mcp_server import WorkspaceFiles

        if entry.get("project_id") != self.project_id or not isinstance(
            entry.get("source"), str
        ):
            return False
        cache = getattr(self, "_fs_current_cache", None)
        cache_key = (entry["source"], str(entry.get("content_hash", "")))
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        try:
            path = WorkspaceFiles(self.docs, max_bytes=MAX_DOCUMENT_BYTES)._path(
                entry["source"]
            )
            raw = path.read_bytes()
            raw.decode("utf-8")
            ok = sha256(raw).hexdigest() == entry.get("content_hash")
        except (ValueError, OSError, UnicodeError):
            ok = False
        if cache is not None:
            cache[cache_key] = ok
        return ok

    def search(self, query: str) -> list[dict]:
        with self.lock:
            state = read_index_state(self.vectors)
            if state["status"] in {"failed", "indexing"}:
                raise KnowledgeUnavailable(
                    "Project index is unavailable; rebuild required"
                )
            if (
                self.milvus is None and self.db is None
            ) or state.get("job_id") != self._generation:
                self._open_index()
            self._fs_current_cache = {}
            try:
                return self._search(query)
            finally:
                self._fs_current_cache = None

    @staticmethod
    def _excerpt(content: str, query: str) -> str:
        if len(content) <= MAX_EVIDENCE_CHARS:
            return content
        lowered = content.casefold()
        # Preserve original text (including whitespace) for quote verification.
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

    def _dense_search_milvus(self, query: str, milvus_store) -> list[dict]:
        query_vector = self.embedder.get_embedding(query)
        hits = milvus_store.search(self.project_id, query_vector, limit=20)
        best_by_source: dict[str, dict] = {}
        for hit in hits:
            score = float(hit.get("score", 0.0))
            if score < self.min_score:
                continue
            entry = {
                "source": hit["source"],
                "content": hit["content"],
                "section_path": hit.get("section_path", "root"),
                "score": round(score, 4),
                "dense_score": round(score, 4),
                "project_id": self.project_id,
                "content_hash": hit["content_hash"],
                "evidence_id": hit.get("evidence_id")
                or f"knowledge:{self.project_id}:{hit['source']}:{hit['content_hash'][:12]}",
            }
            if not self._current(entry):
                continue
            prev = best_by_source.get(entry["source"])
            if prev is None or entry["dense_score"] > prev["dense_score"]:
                best_by_source[entry["source"]] = entry
        return sorted(
            best_by_source.values(), key=lambda e: (-e["dense_score"], e["source"])
        )

    def _dense_search_lancedb(self, query: str) -> list[dict]:
        if self.db is None or not self.db.exists():
            return []
        docs = self.db.search(query, limit=20)
        query_vector = np.array(self.embedder.get_embedding(query))
        best_by_source: dict[str, dict] = {}
        for doc in docs:
            if doc.meta_data.get("project_id", "default") != self.project_id:
                continue
            vector = np.array(self.embedder.get_embedding(doc.content))
            score = float(
                np.dot(query_vector, vector)
                / max(np.linalg.norm(query_vector) * np.linalg.norm(vector), 1e-12)
            )
            if score < self.min_score:
                continue
            entry = {
                "source": doc.meta_data.get("source", doc.name),
                "content": doc.content,
                "section_path": doc.meta_data.get("section_path", "root"),
                "score": round(score, 4),
                "dense_score": round(score, 4),
                "project_id": self.project_id,
                "content_hash": doc.meta_data.get(
                    "content_hash", sha256(doc.content.encode()).hexdigest()
                ),
                "evidence_id": doc.meta_data.get(
                    "evidence_id", f"knowledge:{self.project_id}:{doc.name}"
                ),
            }
            if not self._current(entry):
                continue
            prev = best_by_source.get(entry["source"])
            if prev is None or entry["dense_score"] > prev["dense_score"]:
                best_by_source[entry["source"]] = entry
        return sorted(
            best_by_source.values(), key=lambda e: (-e["dense_score"], e["source"])
        )

    def _bm25_search(self, query: str) -> list[dict]:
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
        query_tokens = list(dict.fromkeys(self._tokenize(query)))
        if not catalog or not query_tokens:
            return []

        # Score the query-anchored excerpt window so tail matches in large docs are
        # not drowned out by document length normalization.
        excerpts = [self._excerpt(e["content"], query) for e in catalog]
        doc_counters = [Counter(self._tokenize(text)) for text in excerpts]
        doc_lengths = [max(1, sum(c.values())) for c in doc_counters]
        avg_dl = sum(doc_lengths) / len(doc_lengths)
        n_docs = len(catalog)

        df = {
            term: sum(1 for c in doc_counters if c.get(term, 0) > 0)
            for term in query_tokens
        }
        idf = {
            term: math.log((n_docs - count + 0.5) / (count + 0.5) + 1.0) + 0.5
            for term, count in df.items()
        }
        total_idf = max(1e-9, sum(idf.values()))

        hits: list[dict] = []
        for entry, excerpt, counter, dl in zip(
            catalog, excerpts, doc_counters, doc_lengths
        ):
            matched_terms = [t for t in query_tokens if counter.get(t, 0) > 0]
            if not matched_terms:
                continue
            bm25_raw = 0.0
            matched_idf = 0.0
            for term in matched_terms:
                tf = counter[term]
                denom = tf + _BM25_K1 * (1.0 - _BM25_B + _BM25_B * (dl / avg_dl))
                bm25_raw += idf[term] * (tf * (_BM25_K1 + 1.0)) / max(denom, 1e-9)
                matched_idf += idf[term]
            coverage = matched_idf / total_idf
            bm25_norm = bm25_raw / (bm25_raw + 1.2)
            score = max(bm25_norm, coverage * 0.85)
            if score >= self.min_score:
                hits.append(
                    {
                        **entry,
                        "content": excerpt,
                        "score": round(score, 4),
                        "lexical_score": round(score, 4),
                        "bm25_raw": round(bm25_raw, 4),
                    }
                )
        hits.sort(key=lambda e: (-e["lexical_score"], e["source"]))
        return hits

    def _search(self, query: str) -> list[dict]:
        if not query.strip():
            return []

        milvus_store = getattr(self, "milvus", None)
        use_milvus = milvus_store is not None
        dense_backend = "milvus" if use_milvus else "lancedb"
        dense_hits = (
            self._dense_search_milvus(query, milvus_store)
            if use_milvus
            else self._dense_search_lancedb(query)
        )
        bm25_hits = self._bm25_search(query)

        if not dense_hits and not bm25_hits:
            return []

        # Reciprocal Rank Fusion (RRF, k=60)
        dense_rank = {e["source"]: idx + 1 for idx, e in enumerate(dense_hits)}
        bm25_rank = {e["source"]: idx + 1 for idx, e in enumerate(bm25_hits)}
        dense_map = {e["source"]: e for e in dense_hits}
        bm25_map = {e["source"]: e for e in bm25_hits}

        fused: list[dict] = []
        for source in set(dense_map) | set(bm25_map):
            d_entry = dense_map.get(source)
            b_entry = bm25_map.get(source)
            rrf = 0.0
            if source in dense_rank:
                rrf += 1.0 / (_RRF_K + dense_rank[source])
            if source in bm25_rank:
                rrf += 1.0 / (_RRF_K + bm25_rank[source])

            base = dict(d_entry or b_entry)
            # Prefer lexical excerpt when BM25 matched a specific passage in a long document.
            if b_entry is not None:
                base["content"] = b_entry["content"]
            base["dense_score"] = round(d_entry["dense_score"], 4) if d_entry else 0.0
            base["lexical_score"] = round(b_entry["lexical_score"], 4) if b_entry else 0.0
            base["rrf_score"] = round(rrf, 6)
            base["score"] = round(
                max(base["dense_score"], base["lexical_score"]), 4
            )
            if d_entry and b_entry:
                base["retrieval_method"] = f"{dense_backend}+bm25"
            elif d_entry:
                base["retrieval_method"] = dense_backend
            else:
                base["retrieval_method"] = "bm25"
            fused.append(base)

        fused.sort(key=lambda e: (-e["rrf_score"], -e["score"], e["source"]))
        candidates = fused[:12]

        reranker = getattr(self, "reranker", None)
        if reranker is not None and candidates:
            passages = [
                self._excerpt(item["content"], query) for item in candidates
            ]
            try:
                rerank_scores = reranker.score(query, passages)
                for item, r_score in zip(candidates, rerank_scores):
                    item["rerank_score"] = round(float(r_score), 4)
                    item["retrieval_method"] = f"{item['retrieval_method']}+rerank"
                candidates.sort(
                    key=lambda e: (
                        -(0.7 * e["rerank_score"] + 0.3 * e["score"]),
                        -e["rrf_score"],
                        e["source"],
                    )
                )
            except Exception:
                # Fail open to RRF ranking if optional ONNX reranker is unavailable.
                pass

        return [
            {**entry, "content": self._excerpt(entry["content"], query)}
            for entry in candidates[:5]
        ]
