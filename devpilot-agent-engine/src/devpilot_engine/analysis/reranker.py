"""Bounded process-wide Cross-Encoder reranker using FastEmbed ONNX."""

from __future__ import annotations

import math
import os
from functools import lru_cache
from threading import RLock
from typing import Sequence

from fastembed.rerank.cross_encoder import TextCrossEncoder

DEFAULT_RERANKER_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
_rerank_lock = RLock()


def reranker_enabled() -> bool:
    return os.getenv("DEVPILOT_RERANKER_ENABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def reranker_model_id() -> str:
    return os.getenv("DEVPILOT_RERANKER_MODEL", DEFAULT_RERANKER_MODEL).strip() or (
        DEFAULT_RERANKER_MODEL
    )


def _sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-min(value, 60.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(value, -60.0))
    return z / (1.0 + z)


@lru_cache(maxsize=1)
def _cross_encoder(model_name: str) -> TextCrossEncoder:
    cache_dir = os.getenv("FASTEMBED_CACHE_PATH") or None
    return TextCrossEncoder(
        model_name=model_name,
        threads=1,
        cache_dir=cache_dir,
        enable_cpu_mem_arena=False,
    )


class BoundedCrossEncoderReranker:
    """Thread-safe lazy ONNX Cross-Encoder with bounded memory and normalized scores."""

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or reranker_model_id()

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        if not documents:
            return []
        with _rerank_lock:
            encoder = _cross_encoder(self.model_name)
            raw_scores = list(encoder.rerank(query, list(documents), batch_size=16))
        return [round(_sigmoid(float(s)), 4) for s in raw_scores]


@lru_cache(maxsize=1)
def get_reranker(model_name: str | None = None) -> BoundedCrossEncoderReranker:
    return BoundedCrossEncoderReranker(model_name=model_name or reranker_model_id())
