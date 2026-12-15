"""One lazy ONNX model per process, with bounded inference memory and L1/L2 query vector cache."""

from __future__ import annotations

import asyncio
import hashlib
import os
import struct
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from threading import RLock
from typing import Any

from agno.knowledge.embedder.fastembed import FastEmbedEmbedder
from fastembed import TextEmbedding

MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_client_lock = RLock()
_cache_lock = RLock()
_redis_lock = RLock()
_inflight_lock = RLock()

_EMBED_CACHE_MAX_TEXT_CHARS = 2048
_REDIS_KEY_PREFIX = "devpilot:embed:v1:"


class _Flight:
    __slots__ = ("event", "result", "error")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: tuple[float, ...] | None = None
        self.error: BaseException | None = None


_inflight: dict[str, _Flight] = {}
_async_inflight: dict[tuple[int, str], asyncio.Future] = {}

_l1_cache: OrderedDict[str, tuple[float, tuple[float, ...]]] = OrderedDict()
_stats = {"l1_hits": 0, "l2_hits": 0, "misses": 0, "singleflight_shared": 0}
_redis_client: Any = None
_redis_initialized = False


def _cache_ttl_sec() -> int:
    try:
        return max(0, int(os.getenv("DEVPILOT_EMBED_CACHE_TTL_SEC", "300")))
    except ValueError:
        return 300


def _cache_max_size() -> int:
    try:
        return max(16, int(os.getenv("DEVPILOT_EMBED_CACHE_MAX_SIZE", "1024")))
    except ValueError:
        return 1024


def _embed_threads() -> int:
    try:
        return max(1, int(os.getenv("DEVPILOT_EMBED_THREADS", "1")))
    except ValueError:
        return 1


def _get_redis():
    global _redis_client, _redis_initialized
    host = os.getenv("DEVPILOT_REDIS_HOST", "").strip()
    if not host:
        return None
    if _redis_initialized:
        return _redis_client
    with _redis_lock:
        if _redis_initialized:
            return _redis_client
        try:
            import redis

            _redis_client = redis.Redis(
                host=host,
                port=int(os.getenv("DEVPILOT_REDIS_PORT", "6379")),
                password=os.getenv("DEVPILOT_REDIS_PASSWORD") or None,
                socket_timeout=0.5,
                socket_connect_timeout=0.5,
                max_connections=16,
            )
        except Exception:
            _redis_client = None
        _redis_initialized = True
        return _redis_client


def _cache_key(model_id: str, text: str) -> str:
    return hashlib.sha256(f"{model_id}\0{text}".encode("utf-8")).hexdigest()


def _pack_vector(vec: list[float] | tuple[float, ...]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack_vector(raw: bytes) -> tuple[float, ...] | None:
    if not raw or len(raw) % 4 != 0:
        return None
    count = len(raw) // 4
    return struct.unpack(f"<{count}f", raw)


def _l1_get(key: str, now: float) -> list[float] | None:
    with _cache_lock:
        item = _l1_cache.get(key)
        if item is None:
            return None
        expires_at, vec = item
        if expires_at <= now:
            _l1_cache.pop(key, None)
            return None
        _l1_cache.move_to_end(key)
        _stats["l1_hits"] += 1
        return list(vec)


def _l1_put(key: str, vec: tuple[float, ...], ttl: int, now: float) -> None:
    max_size = _cache_max_size()
    with _cache_lock:
        _l1_cache[key] = (now + ttl, vec)
        _l1_cache.move_to_end(key)
        while len(_l1_cache) > max_size:
            _l1_cache.popitem(last=False)


def _l2_get(key: str, ttl: int, now: float) -> list[float] | None:
    client = _get_redis()
    if client is None:
        return None
    try:
        raw = client.get(_REDIS_KEY_PREFIX + key)
        if not isinstance(raw, (bytes, bytearray)):
            return None
        vec = _unpack_vector(bytes(raw))
        if vec is None:
            return None
        _l1_put(key, vec, ttl, now)
        with _cache_lock:
            _stats["l2_hits"] += 1
        return list(vec)
    except Exception:
        return None


def _l2_put(key: str, vec: tuple[float, ...], ttl: int) -> None:
    client = _get_redis()
    if client is None:
        return
    try:
        client.setex(_REDIS_KEY_PREFIX + key, ttl, _pack_vector(vec))
    except Exception:
        pass


def embedding_cache_stats() -> dict[str, int]:
    with _cache_lock:
        return {**_stats, "l1_size": len(_l1_cache)}


def clear_embedding_cache() -> None:
    with _cache_lock:
        _l1_cache.clear()
        _stats["l1_hits"] = 0
        _stats["l2_hits"] = 0
        _stats["misses"] = 0
        _stats["singleflight_shared"] = 0
    with _inflight_lock:
        _inflight.clear()
    _async_inflight.clear()


@lru_cache(maxsize=1)
def _client(model):
    return TextEmbedding(
        model_name=model, threads=_embed_threads(), enable_cpu_mem_arena=False
    )


class BoundedFastEmbedder(FastEmbedEmbedder):
    @property
    def client(self):
        with _client_lock:
            return _client(self.id)

    def _compute_and_store(self, text: str, key: str, ttl: int) -> tuple[float, ...]:
        vector = super().get_embedding(text)
        vec_tuple = tuple(float(x) for x in vector)
        now = time.monotonic()
        with _cache_lock:
            _stats["misses"] += 1
        _l1_put(key, vec_tuple, ttl, now)
        _l2_put(key, vec_tuple, ttl)
        return vec_tuple

    def get_embedding(self, text):
        ttl = _cache_ttl_sec()
        cacheable = (
            ttl > 0
            and isinstance(text, str)
            and 0 < len(text) <= _EMBED_CACHE_MAX_TEXT_CHARS
        )
        if not cacheable:
            return super().get_embedding(text)

        key = _cache_key(self.id, text)
        now = time.monotonic()
        cached = _l1_get(key, now)
        if cached is not None:
            return cached
        cached = _l2_get(key, ttl, now)
        if cached is not None:
            return cached

        # Fine-grained per-key Single-Flight: concurrent requests for the SAME key
        # share one upstream computation while DIFFERENT keys run concurrently without blocking.
        with _inflight_lock:
            cached = _l1_get(key, time.monotonic())
            if cached is not None:
                return cached
            flight = _inflight.get(key)
            if flight is None:
                flight = _Flight()
                _inflight[key] = flight
                is_owner = True
            else:
                is_owner = False

        if not is_owner:
            flight.event.wait()
            if flight.error is not None:
                raise flight.error
            with _cache_lock:
                _stats["singleflight_shared"] += 1
            return list(flight.result or ())

        try:
            vec_tuple = self._compute_and_store(text, key, ttl)
            flight.result = vec_tuple
            return list(vec_tuple)
        except BaseException as exc:
            flight.error = exc
            raise
        finally:
            with _inflight_lock:
                _inflight.pop(key, None)
            flight.event.set()

    async def aget_embedding(self, text: str) -> list[float]:
        """Async per-key Single-Flight using asyncio.Future so distinct keys run concurrently."""
        ttl = _cache_ttl_sec()
        cacheable = (
            ttl > 0
            and isinstance(text, str)
            and 0 < len(text) <= _EMBED_CACHE_MAX_TEXT_CHARS
        )
        if not cacheable:
            return await asyncio.to_thread(super().get_embedding, text)

        key = _cache_key(self.id, text)
        now = time.monotonic()
        cached = _l1_get(key, now)
        if cached is not None:
            return cached
        cached = _l2_get(key, ttl, now)
        if cached is not None:
            return cached

        loop = asyncio.get_running_loop()
        loop_key = (id(loop), key)
        existing = _async_inflight.get(loop_key)
        if existing is not None:
            vec_tuple = await asyncio.shield(existing)
            with _cache_lock:
                _stats["singleflight_shared"] += 1
            return list(vec_tuple)

        future: asyncio.Future[tuple[float, ...]] = loop.create_future()
        _async_inflight[loop_key] = future
        try:
            vec_tuple = await asyncio.to_thread(self._compute_and_store, text, key, ttl)
            if not future.done():
                future.set_result(vec_tuple)
            return list(vec_tuple)
        except BaseException as exc:
            if not future.done():
                future.set_exception(exc)
                # Mark exception retrieved so zero-waiter failures do not log unretrieved future warnings.
                future.exception()
            raise
        finally:
            _async_inflight.pop(loop_key, None)


@lru_cache(maxsize=1)
def get_embedder(model=MODEL_ID, dimensions=384):
    return BoundedFastEmbedder(id=model, dimensions=dimensions)
