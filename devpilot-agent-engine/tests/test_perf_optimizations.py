"""Unit tests for load-benchmark-driven performance optimizations."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from unittest.mock import MagicMock

import pika
import pytest

from devpilot_engine.analysis import embedding
from devpilot_engine.analysis.knowledge import ProjectKnowledge
from devpilot_engine.messaging import outbox, outbox_wake
from devpilot_engine.storage import database as engine_db


def test_embedding_l1_cache_hits_and_skips_long_documents(monkeypatch):
    embedding.clear_embedding_cache()
    monkeypatch.delenv("DEVPILOT_REDIS_HOST", raising=False)
    monkeypatch.setenv("DEVPILOT_EMBED_CACHE_TTL_SEC", "300")
    monkeypatch.setenv("DEVPILOT_EMBED_CACHE_MAX_SIZE", "32")

    calls = []

    def fake_super(self, text):
        calls.append(text)
        return [0.25, 0.5, 0.75, 1.0]

    monkeypatch.setattr(embedding.FastEmbedEmbedder, "get_embedding", fake_super)
    embedder = embedding.BoundedFastEmbedder(id="test-model", dimensions=4)

    v1 = embedder.get_embedding("how does redis pubsub sse work")
    v2 = embedder.get_embedding("how does redis pubsub sse work")
    assert v1 == [0.25, 0.5, 0.75, 1.0]
    assert v2 == v1
    assert len(calls) == 1

    # Mutating returned list must not corrupt cached tuple.
    v1[0] = 999.0
    assert embedder.get_embedding("how does redis pubsub sse work")[0] == 0.25

    stats = embedding.embedding_cache_stats()
    assert stats["misses"] == 1
    assert stats["l1_hits"] == 2

    # Long documents (>2048 chars) bypass the query vector cache.
    big_doc = "x" * 2500
    embedder.get_embedding(big_doc)
    embedder.get_embedding(big_doc)
    assert len(calls) == 3
    embedding.clear_embedding_cache()


def test_embedding_l2_redis_pack_unpack_and_fail_open(monkeypatch):
    embedding.clear_embedding_cache()
    monkeypatch.setenv("DEVPILOT_EMBED_CACHE_TTL_SEC", "300")

    store: dict[str, bytes] = {}
    fake_redis = MagicMock()
    fake_redis.get.side_effect = lambda k: store.get(k)
    fake_redis.setex.side_effect = lambda k, ttl, val: store.__setitem__(k, val)

    monkeypatch.setattr(embedding, "_get_redis", lambda: fake_redis)
    calls = []
    monkeypatch.setattr(
        embedding.FastEmbedEmbedder,
        "get_embedding",
        lambda self, text: (calls.append(text) or [0.125, -0.5, 0.75, 0.25]),
    )
    embedder = embedding.BoundedFastEmbedder(id="test-l2", dimensions=4)

    first = embedder.get_embedding("milvus hybrid search")
    assert len(calls) == 1
    assert len(store) == 1

    # Clear L1 only -> next call must hit L2 Redis without invoking ONNX.
    embedding.clear_embedding_cache()
    second = embedder.get_embedding("milvus hybrid search")
    assert len(calls) == 1
    assert second == pytest.approx(first, abs=1e-6)
    assert embedding.embedding_cache_stats()["l2_hits"] == 1

    # Redis outage must fail open cleanly.
    embedding.clear_embedding_cache()
    fake_redis.get.side_effect = RuntimeError("redis down")
    fake_redis.setex.side_effect = RuntimeError("redis down")
    third = embedder.get_embedding("milvus hybrid search")
    assert len(calls) == 2
    assert third == pytest.approx(first, abs=1e-6)
    embedding.clear_embedding_cache()


def test_knowledge_search_deduplicates_filesystem_verification(tmp_path, monkeypatch):
    docs_dir = tmp_path / "docs"
    vectors_dir = tmp_path / "vectors"
    docs_dir.mkdir()
    vectors_dir.mkdir()

    content = "Redis Pub/Sub SSE event delivery architecture guide."
    doc_path = docs_dir / "ARCH.md"
    doc_path.write_text(content, encoding="utf-8")
    digest = sha256(content.encode("utf-8")).hexdigest()

    (vectors_dir / ".published").write_text("gen-1", encoding="utf-8")
    (vectors_dir / ".index-state.json").write_text(
        json.dumps({"status": "ready", "job_id": "gen-1", "backend": "milvus"}),
        encoding="utf-8",
    )
    (vectors_dir / "project-documents.json").write_text(
        json.dumps(
            [
                {
                    "source": "ARCH.md",
                    "content": content,
                    "project_id": "proj-1",
                    "content_hash": digest,
                    "evidence_id": "knowledge:proj-1:ARCH.md:abc",
                }
            ]
        ),
        encoding="utf-8",
    )

    fake_milvus = MagicMock()
    # Return two chunks from the exact same document to trigger repeated _current() calls.
    fake_milvus.search.return_value = [
        {"source": "ARCH.md", "content": content, "score": 0.91, "content_hash": digest},
        {"source": "ARCH.md", "content": content, "score": 0.85, "content_hash": digest},
    ]

    fake_embedder = MagicMock()
    fake_embedder.get_embedding.return_value = [0.1, 0.2, 0.3, 0.4]
    monkeypatch.setattr(
        "devpilot_engine.analysis.knowledge.get_embedder", lambda *a, **kw: fake_embedder
    )

    pk = ProjectKnowledge(
        docs_dir,
        vectors_dir,
        project_id="proj-1",
        milvus_store=fake_milvus,
        reranker=None,
    )

    read_count = 0
    orig_read_bytes = Path.read_bytes

    def counting_read_bytes(self):
        nonlocal read_count
        if self.name == "ARCH.md":
            read_count += 1
        return orig_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)

    hits = pk.search("Redis Pub/Sub SSE")
    assert len(hits) == 1
    assert hits[0]["source"] == "ARCH.md"
    # 2 Milvus chunks + 1 BM25 catalog entry -> file must be read & hashed only ONCE.
    assert read_count == 1
    # Cache must be cleared immediately after search() completes.
    assert pk._fs_current_cache is None


def test_outbox_reuses_persistent_amqp_channel_and_reconnects_on_error(monkeypatch):
    outbox.reset_publisher_connection()
    created_connections = []
    published_messages = []

    class FakeChannel:
        def __init__(self, fail_first=False):
            self.is_open = True
            self.confirmed = False
            self.fail_first = fail_first

        def confirm_delivery(self):
            self.confirmed = True

        def basic_publish(self, exchange, routing_key, body, properties, mandatory=True):
            if self.fail_first:
                self.fail_first = False
                raise pika.exceptions.AMQPConnectionError("stale connection")
            published_messages.append((exchange, routing_key, properties.message_id))

        def close(self):
            self.is_open = False

    class FakeConnection:
        def __init__(self, fail_first=False):
            self.is_open = True
            self.fail_first = fail_first

        def channel(self):
            return FakeChannel(fail_first=self.fail_first)

        def process_data_events(self, time_limit=0):
            pass

        def close(self):
            self.is_open = False

    conn_plan = [FakeConnection(fail_first=False), FakeConnection(fail_first=False)]
    idx = 0

    def fake_broker():
        nonlocal idx
        conn = conn_plan[min(idx, len(conn_plan) - 1)]
        idx += 1
        created_connections.append(conn)
        return conn

    events_queue = [
        ({"message_id": "m-1", "wire": json.dumps({"message_type": "execution.started.v1"})}, "t-1"),
        ({"message_id": "m-2", "wire": json.dumps({"message_type": "execution.finished.v1"})}, "t-2"),
    ]
    completed = []
    retried = []

    monkeypatch.setattr(outbox, "broker", fake_broker)
    monkeypatch.setattr(outbox, "claim_event", lambda: events_queue.pop(0) if events_queue else None)
    monkeypatch.setattr(outbox, "complete_event", lambda mid, tok: completed.append((mid, tok)))
    monkeypatch.setattr(outbox, "retry_event", lambda mid, tok: retried.append((mid, tok)))

    assert outbox.publish() is True
    assert outbox.publish() is True
    assert outbox.publish() is False
    # Both events reused ONE AMQP connection instead of opening 2 TCP connections.
    assert len(created_connections) == 1
    assert completed == [("m-1", "t-1"), ("m-2", "t-2")]
    assert retried == []

    # Simulate stale AMQP connection -> automatic reconnect on next publish.
    outbox._channel.fail_first = True
    events_queue.append(
        ({"message_id": "m-3", "wire": json.dumps({"message_type": "execution.started.v1"})}, "t-3")
    )
    assert outbox.publish() is True
    assert len(created_connections) == 2
    assert completed[-1] == ("m-3", "t-3")
    assert retried == []
    outbox.reset_publisher_connection()


def test_outbox_wake_fails_open_without_redis(monkeypatch):
    monkeypatch.delenv("DEVPILOT_REDIS_HOST", raising=False)
    monkeypatch.setattr(outbox_wake, "_pub_initialized", False)
    monkeypatch.setattr(outbox_wake, "_pub_client", None)
    assert outbox_wake.notify_outbox_ready() is False

    listener = outbox_wake.OutboxWakeListener()
    assert listener.wait(timeout_sec=0.02) is False
    listener.close()


def test_embedding_singleflight_deduplicates_same_key_and_runs_distinct_keys_in_parallel(monkeypatch):
    embedding.clear_embedding_cache()
    monkeypatch.delenv("DEVPILOT_REDIS_HOST", raising=False)
    monkeypatch.setenv("DEVPILOT_EMBED_CACHE_TTL_SEC", "300")

    # 1. Distinct keys must execute concurrently (a global lock would deadlock this Barrier(2)).
    barrier = threading.Barrier(2, timeout=2.0)

    def parallel_super(self, text):
        if text in ("distinct-a", "distinct-b"):
            barrier.wait()
            return [1.0, 0.0] if text == "distinct-a" else [0.0, 1.0]
        time.sleep(0.05)
        return [0.5, 0.5]

    monkeypatch.setattr(embedding.FastEmbedEmbedder, "get_embedding", parallel_super)
    embedder = embedding.BoundedFastEmbedder(id="test-sf-parallel", dimensions=2)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_a = pool.submit(embedder.get_embedding, "distinct-a")
        f_b = pool.submit(embedder.get_embedding, "distinct-b")
        assert f_a.result(timeout=3.0) == [1.0, 0.0]
        assert f_b.result(timeout=3.0) == [0.0, 1.0]

    # 2. Same key across 4 concurrent callers computes strictly once and cleans up inflight table.
    same_calls = 0
    same_lock = threading.Lock()

    def counted_super(self, text):
        nonlocal same_calls
        with same_lock:
            same_calls += 1
        time.sleep(0.05)
        return [0.25, 0.75]

    monkeypatch.setattr(embedding.FastEmbedEmbedder, "get_embedding", counted_super)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: embedder.get_embedding("shared-cold-key"), range(4)))
    assert results == [[0.25, 0.75]] * 4
    assert same_calls == 1
    assert embedding.embedding_cache_stats()["singleflight_shared"] >= 3
    assert embedding._inflight == {}
    embedding.clear_embedding_cache()


def test_embedding_async_singleflight_uses_per_key_future_and_cleans_up_on_error(monkeypatch):
    embedding.clear_embedding_cache()
    monkeypatch.delenv("DEVPILOT_REDIS_HOST", raising=False)
    monkeypatch.setenv("DEVPILOT_EMBED_CACHE_TTL_SEC", "300")

    calls: list[str] = []

    def slow_embed(self, text):
        calls.append(text)
        time.sleep(0.04)
        if text == "boom-key":
            raise RuntimeError("onnx boom")
        return [0.1, 0.9] if text == "async-same" else [0.9, 0.1]

    monkeypatch.setattr(embedding.FastEmbedEmbedder, "get_embedding", slow_embed)
    embedder = embedding.BoundedFastEmbedder(id="test-sf-async", dimensions=2)

    async def _run():
        r1, r2, r3 = await asyncio.gather(
            embedder.aget_embedding("async-same"),
            embedder.aget_embedding("async-same"),
            embedder.aget_embedding("async-other"),
        )
        assert r1 == [0.1, 0.9]
        assert r2 == [0.1, 0.9]
        assert r3 == [0.9, 0.1]
        assert len(calls) == 2

        with pytest.raises(RuntimeError, match="onnx boom"):
            await embedder.aget_embedding("boom-key")

    asyncio.run(_run())
    assert embedding._async_inflight == {}
    embedding.clear_embedding_cache()


def test_mysql_database_reuses_pooled_connections_and_rolls_back_on_error(monkeypatch):
    engine_db.reset_database_pool()
    monkeypatch.setenv("DEVPILOT_DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DEVPILOT_DB_PORT", "3306")
    monkeypatch.setenv("DEVPILOT_DB_USER", "devpilot")
    monkeypatch.setenv("DEVPILOT_DB_PASSWORD", "secret")
    monkeypatch.setenv("DEVPILOT_DB_POOL_SIZE", "2")
    monkeypatch.setenv("DEVPILOT_DB_MAX_OVERFLOW", "2")

    created = []

    class FakeConn:
        def __init__(self, idx: int):
            self.idx = idx
            self.rollbacks = 0
            self.commits = 0
            self.pings = 0
            self.closed = False

        def ping(self, reconnect=True):
            self.pings += 1

        def cursor(self):
            return MagicMock()

        def commit(self):
            self.commits += 1

        def rollback(self):
            self.rollbacks += 1

        def close(self):
            self.closed = True

    def fake_raw_connect(host, port, user, password, db_name):
        conn = FakeConn(len(created) + 1)
        created.append(conn)
        return conn

    monkeypatch.setattr(engine_db, "_raw_connect", fake_raw_connect)
    try:
        for _ in range(5):
            with engine_db.database() as conn:
                conn.commit()
        # 5 sequential checkouts reused a SINGLE underlying PyMySQL connection!
        assert len(created) == 1
        assert created[0].commits == 5
        assert created[0].closed is False

        stats = engine_db.database_pool_stats()
        assert stats["pools"] == 1
        assert stats["checkedin"] == 1
        assert stats["checkedout"] == 0

        # Error inside context triggers rollback and returns connection to pool.
        with pytest.raises(ValueError, match="query failed"):
            with engine_db.database():
                raise ValueError("query failed")
        assert created[0].rollbacks >= 1
        assert engine_db.database_pool_stats()["checkedout"] == 0
    finally:
        engine_db.reset_database_pool()
