"""Unit tests for Phase 2 structure-aware chunking, Milvus incremental sync, BM25+RRF, and reranking."""

from __future__ import annotations

import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

import httpx

from devpilot_engine.analysis.chunking import chunk_document
from devpilot_engine.analysis.knowledge import ProjectKnowledge
from devpilot_engine.analysis.milvus_store import MilvusVectorStore


class ChunkingTests(unittest.TestCase):
    def test_markdown_chunking_preserves_heading_breadcrumbs_and_fenced_code(self):
        doc = (
            "# Architecture\n"
            "High-level system overview.\n\n"
            "## Storage\n"
            "### Milvus\n"
            "```python\n"
            "# not a heading inside code\n"
            "def connect():\n"
            "    return 'milvus'\n"
            "```\n"
            "Uses COSINE index with tenant isolation.\n\n"
            "## Observability\n"
            "Tracks TTFT and token usage.\n"
        )
        chunks = chunk_document(
            project_scope="scope-1",
            source="arch.md",
            content=doc,
            content_hash=sha256(doc.encode()).hexdigest(),
            max_chars=500,
        )
        paths = [c.section_path for c in chunks]
        self.assertIn("Architecture > Storage > Milvus", paths)
        self.assertIn("Architecture > Observability", paths)
        milvus_chunk = next(c for c in chunks if c.section_path == "Architecture > Storage > Milvus")
        self.assertIn("# not a heading inside code", milvus_chunk.content)
        self.assertIn("return 'milvus'", milvus_chunk.content)
        for chunk in chunks:
            self.assertIn(chunk.content, doc)

    def test_code_chunking_splits_top_level_symbols_with_line_numbers(self):
        code = (
            "def first_helper(x):\n"
            "    return x + 1\n\n"
            "class RetryPolicy:\n"
            "    def execute(self):\n"
            "        return True\n"
        )
        chunks = chunk_document(
            project_scope="scope-1",
            source="retry.py",
            content=code,
            content_hash=sha256(code.encode()).hexdigest(),
            max_chars=400,
        )
        self.assertEqual(len(chunks), 2)
        self.assertTrue(chunks[0].section_path.startswith("def first_helper(x) (L1-"))
        self.assertTrue(chunks[1].section_path.startswith("class RetryPolicy (L"))


class MilvusIncrementalSyncTests(unittest.TestCase):
    def _make_fake_milvus(self):
        state = {"dbs": ["default"], "colls": set(), "rows": {}}

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode())
            path = request.url.path
            if path.endswith("/databases/list"):
                return httpx.Response(200, json={"code": 0, "data": state["dbs"]})
            if path.endswith("/databases/create"):
                state["dbs"].append(body["dbName"])
                return httpx.Response(200, json={"code": 0, "data": {}})
            if path.endswith("/collections/list"):
                return httpx.Response(200, json={"code": 0, "data": list(state["colls"])})
            if path.endswith("/collections/create"):
                state["colls"].add(body["collectionName"])
                return httpx.Response(200, json={"code": 0, "data": {}})
            if path.endswith("/entities/query"):
                scope = body["filter"].split('"')[1]
                matched = [r for r in state["rows"].values() if r["project_scope"] == scope]
                offset = body.get("offset", 0)
                limit = body.get("limit", 500)
                return httpx.Response(200, json={"code": 0, "data": matched[offset : offset + limit]})
            if path.endswith("/entities/upsert"):
                for row in body["data"]:
                    state["rows"][row["chunk_id"]] = row
                return httpx.Response(200, json={"code": 0, "data": {"upsertCount": len(body["data"])}})
            if path.endswith("/entities/delete"):
                parts = body["filter"].split('"')
                scope = parts[1]
                src = parts[3] if len(parts) > 3 else None
                removed = 0
                for cid in list(state["rows"].keys()):
                    row = state["rows"][cid]
                    if row["project_scope"] == scope and (src is None or row["source"] == src):
                        del state["rows"][cid]
                        removed += 1
                return httpx.Response(200, json={"code": 0, "data": {"deleteCount": removed}})
            if path.endswith("/entities/search"):
                scope = body["filter"].split('"')[1]
                matched = [
                    {**r, "distance": 0.91}
                    for r in state["rows"].values()
                    if r["project_scope"] == scope
                ]
                return httpx.Response(200, json={"code": 0, "data": matched[: body["limit"]]})
            return httpx.Response(404, json={"code": 404, "message": "unknown"})

        store = MilvusVectorStore(
            uri="http://milvus.test:19530",
            dimensions=4,
            transport=httpx.MockTransport(handler),
        )
        return store, state

    @staticmethod
    def _entry(scope: str, source: str, content: str) -> dict:
        h = sha256(content.encode()).hexdigest()
        return {
            "source": source,
            "content": content,
            "project_id": scope,
            "content_hash": h,
            "evidence_id": f"knowledge:{scope}:{source}:{h[:12]}",
        }

    def test_incremental_sync_skips_unchanged_docs_and_deletes_removed_docs(self):
        store, state = self._make_fake_milvus()
        embed_calls: list[str] = []

        def embed(text: str):
            embed_calls.append(text)
            return [1.0, 0.0, 0.0, 0.0]

        doc_a = self._entry("scope-a", "a.md", "# Alpha\nRetry with jitter.")
        doc_b = self._entry("scope-a", "b.md", "# Beta\nCircuit breaker config.")
        s1 = store.sync_documents("scope-a", [doc_a, doc_b], embed)
        self.assertEqual((s1.embedded_docs, s1.skipped_docs, s1.deleted_docs), (2, 0, 0))
        self.assertEqual(len(embed_calls), 2)

        # Adding doc_c must NOT re-embed unchanged doc_a and doc_b
        embed_calls.clear()
        doc_c = self._entry("scope-a", "c.md", "# Gamma\nMilvus incremental sync.")
        s2 = store.sync_documents("scope-a", [doc_a, doc_b, doc_c], embed)
        self.assertEqual((s2.embedded_docs, s2.skipped_docs, s2.deleted_docs), (1, 2, 0))
        self.assertEqual(len(embed_calls), 1)
        self.assertIn("Milvus incremental sync", embed_calls[0])

        # Deleting doc_b removes only doc_b and skips doc_a & doc_c
        embed_calls.clear()
        s3 = store.sync_documents("scope-a", [doc_a, doc_c], embed)
        self.assertEqual((s3.embedded_docs, s3.skipped_docs, s3.deleted_docs), (0, 2, 1))
        self.assertEqual(len(embed_calls), 0)
        remaining_sources = {r["source"] for r in state["rows"].values()}
        self.assertEqual(remaining_sources, {"a.md", "c.md"})

        # Tenant isolation: scope-b search sees zero chunks from scope-a
        self.assertEqual(store.search("scope-b", [1.0, 0.0, 0.0, 0.0]), [])
        self.assertEqual(len(store.search("scope-a", [1.0, 0.0, 0.0, 0.0])), 2)


class HybridRetrievalAndRerankTests(unittest.TestCase):
    def test_milvus_bm25_rrf_and_cross_encoder_reranker_promote_best_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            doc_generic = "# Overview\nGeneral service retry overview without specifics.\n"
            doc_exact = "# Timeout Spec\nSet connect_timeout=3s and read_timeout=15s with bounded exponential backoff.\n"
            (root / "overview.md").write_bytes(doc_generic.encode("utf-8"))
            (root / "timeout.md").write_bytes(doc_exact.encode("utf-8"))

            h_gen = sha256(doc_generic.encode("utf-8")).hexdigest()
            h_ext = sha256(doc_exact.encode("utf-8")).hexdigest()
            catalog = [
                {
                    "source": "overview.md",
                    "content": doc_generic,
                    "project_id": "scope-1",
                    "content_hash": h_gen,
                    "evidence_id": f"knowledge:scope-1:overview.md:{h_gen[:12]}",
                },
                {
                    "source": "timeout.md",
                    "content": doc_exact,
                    "project_id": "scope-1",
                    "content_hash": h_ext,
                    "evidence_id": f"knowledge:scope-1:timeout.md:{h_ext[:12]}",
                },
            ]
            catalog_path = root / "project-documents.json"
            catalog_path.write_text(json.dumps(catalog), encoding="utf-8")

            class FakeMilvus:
                def search(self, project_scope, query_vector, limit=20):
                    # Deliberately rank overview.md higher in dense recall to prove reranker fixes order
                    return [
                        {
                            "source": "overview.md",
                            "content": doc_generic,
                            "section_path": "Overview",
                            "content_hash": h_gen,
                            "evidence_id": catalog[0]["evidence_id"],
                            "score": 0.85,
                        },
                        {
                            "source": "timeout.md",
                            "content": doc_exact,
                            "section_path": "Timeout Spec",
                            "content_hash": h_ext,
                            "evidence_id": catalog[1]["evidence_id"],
                            "score": 0.62,
                        },
                    ]

            class FakeEmbedder:
                def get_embedding(self, text):
                    return [1.0, 0.0]

            class FakeReranker:
                def score(self, query, passages):
                    return [0.97 if "connect_timeout" in p else 0.15 for p in passages]

            knowledge = ProjectKnowledge.__new__(ProjectKnowledge)
            knowledge.docs = root
            knowledge.project_id = "scope-1"
            knowledge.catalog_path = catalog_path
            knowledge.min_score = 0.25
            knowledge.db = None
            knowledge.milvus = FakeMilvus()
            knowledge.embedder = FakeEmbedder()
            knowledge.reranker = FakeReranker()

            results = knowledge._search("connect_timeout exponential backoff")
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0]["source"], "timeout.md")
            self.assertEqual(results[0]["retrieval_method"], "milvus+bm25+rerank")
            self.assertEqual(results[0]["rerank_score"], 0.97)
            self.assertGreater(results[0]["lexical_score"], 0.25)


if __name__ == "__main__":
    unittest.main()
