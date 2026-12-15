import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from devpilot_engine.analysis.chunking import chunk_document
from devpilot_engine.analysis.knowledge import ProjectKnowledge
from devpilot_engine.api.resource_contracts import Document


class KnowledgeUploadTests(unittest.TestCase):
    def test_resource_metadata_accepts_three_mib_but_not_one_byte_more(self):
        Document(filename="guide.md", content_hash="a" * 64, size_bytes=3145728)
        with self.assertRaises(ValueError):
            Document(filename="guide.md", content_hash="a" * 64, size_bytes=3145729)

    def test_code_upload_extensions_pass_contract_and_hit_code_chunker(self):
        for name in (
            "worker.py",
            "Service.java",
            "adapter.ts",
            "index.js",
            "main.go",
            "schema.sql",
            "config.yaml",
            "manifest.json",
        ):
            doc = Document(filename=name, content_hash="b" * 64, size_bytes=128)
            self.assertEqual(doc.filename, name)

        for rejected in ("binary.exe", "run.sh", ".hidden.py", "bad/path.py"):
            with self.assertRaises(ValueError):
                Document(filename=rejected, content_hash="b" * 64, size_bytes=64)

        py_source = (
            "def first_handler(x: int) -> int:\n    return x + 1\n\n"
            "class RetryWorker:\n    def run(self):\n        return True\n"
        )
        chunks = chunk_document(
            project_scope="proj-code",
            source="worker.py",
            content=py_source,
            content_hash="c" * 64,
        )
        self.assertGreaterEqual(len(chunks), 2)
        self.assertTrue(any("def first_handler" in c.section_path for c in chunks))
        self.assertTrue(any("class RetryWorker" in c.section_path for c in chunks))

        sql_source = (
            "CREATE TABLE jobs (id BIGINT PRIMARY KEY);\n\n"
            "CREATE TABLE events (id BIGINT PRIMARY KEY);\n"
        )
        sql_chunks = chunk_document(
            project_scope="proj-code",
            source="schema.sql",
            content=sql_source,
            content_hash="d" * 64,
        )
        self.assertGreaterEqual(len(sql_chunks), 2)
        self.assertTrue(any("CREATE TABLE jobs" in c.section_path for c in sql_chunks))

    def test_large_original_can_be_verified_and_tampering_is_still_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = "deployment reference\r\n" * 10000
            path = root / "guide.md"
            path.write_bytes(content.encode("utf-8"))
            knowledge = ProjectKnowledge.__new__(ProjectKnowledge)
            knowledge.docs, knowledge.project_id = root, "scope"
            entry = {
                "source": "guide.md",
                "project_id": "scope",
                "content_hash": sha256(content.encode()).hexdigest(),
            }
            self.assertTrue(knowledge._current(entry))
            path.write_text(content + "changed", encoding="utf-8")
            self.assertFalse(knowledge._current(entry))

    def test_lexical_evidence_is_a_bounded_original_excerpt_including_tail_match(self):
        import json

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = "deployment reference\n" * 10000 + "TAIL_COBALT_UPLOAD_FIX"
            (root / "guide.md").write_bytes(content.encode("utf-8"))
            entry = {
                "source": "guide.md",
                "project_id": "scope",
                "content": content,
                "content_hash": sha256(content.encode()).hexdigest(),
                "evidence_id": "knowledge:scope:guide",
            }
            catalog = root / "project-documents.json"
            catalog.write_text(json.dumps([entry]), encoding="utf-8")
            knowledge = ProjectKnowledge.__new__(ProjectKnowledge)
            knowledge.docs, knowledge.project_id, knowledge.catalog_path = (
                root,
                "scope",
                catalog,
            )
            knowledge.min_score = 0.25

            class EmptyVectorDb:
                def exists(self):
                    return True

                def search(self, query, limit):
                    return []

            class Embedder:
                def get_embedding(self, query):
                    return [1.0, 0.0]

            knowledge.db, knowledge.embedder = EmptyVectorDb(), Embedder()
            result = knowledge._search("TAIL_COBALT_UPLOAD_FIX")
            self.assertEqual(len(result), 1)
            self.assertIn("TAIL_COBALT_UPLOAD_FIX", result[0]["content"])
            self.assertLessEqual(len(result[0]["content"]), 4000)
            self.assertIn(result[0]["content"], content)
            self.assertEqual(result[0]["content_hash"], entry["content_hash"])

    def test_simultaneous_embeddings_load_one_model_and_never_overlap_inference(self):
        from devpilot_engine.analysis.embedding import _client, get_embedder

        state = {"loads": 0, "active": 0, "peak": 0}
        lock = threading.Lock()

        class Client:
            def __init__(self, **kwargs):
                state["loads"] += 1

            def embed(self, text, batch_size=256):
                with lock:
                    state["active"] += 1
                    state["peak"] = max(state["peak"], state["active"])
                time.sleep(0.005)
                with lock:
                    state["active"] -= 1
                yield [1.0, 0.0]

        _client.cache_clear()
        try:
            with patch("devpilot_engine.analysis.embedding.TextEmbedding", Client):
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(
                        pool.map(
                            lambda _: get_embedder().get_embedding("evidence"), range(8)
                        )
                    )
                self.assertEqual(results, [[1.0, 0.0]] * 8)
                self.assertEqual(state["loads"], 1)
                self.assertEqual(state["peak"], 1)
        finally:
            _client.cache_clear()


if __name__ == "__main__":
    unittest.main()
