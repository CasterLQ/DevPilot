import asyncio
import math
import re
import time
from typing import Callable, Sequence

import numpy as np

from devpilot_engine.analysis.memory.policies import (
    MemoryCapture,
    MemoryConflict,
    resolve_memory_conflicts,
)

_RECENCY_HALF_LIFE_DAYS = 30.0
_MIN_SEMANTIC_RELEVANCE = 0.22


def _memory_terms(text: str) -> set[str]:
    terms = set(re.findall(r"[a-z][a-z0-9_]{1,}", text.casefold()))
    for phrase in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(phrase) == 1:
            terms.add(phrase)
        else:
            terms.update(phrase[i : i + 2] for i in range(len(phrase) - 1))
    return terms


def _recency_decay(updated_at: float, now: float) -> float:
    age_days = max(0.0, (now - updated_at) / 86400.0)
    return math.exp(-math.log(2.0) * age_days / _RECENCY_HALF_LIFE_DAYS)


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    va = np.asarray(a, dtype=float)
    vb = np.asarray(b, dtype=float)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom <= 1e-12:
        return 0.0
    return max(0.0, float(np.dot(va, vb) / denom))


class MemoryService:
    def __init__(
        self,
        settings,
        store,
        *,
        embed_fn: Callable[[str], Sequence[float]] | None = None,
    ):
        self.store = store
        self.capture = MemoryCapture(settings)
        self.settings = settings
        self._embed_fn = embed_fn
        self.last_conflicts: list[MemoryConflict] = []

    def _get_embed_fn(self) -> Callable[[str], Sequence[float]] | None:
        if self._embed_fn is not None:
            return self._embed_fn
        try:
            from devpilot_engine.analysis.embedding import get_embedder

            embedder = get_embedder(
                self.settings.embedding_model, self.settings.embedding_dimensions
            )
            return embedder.get_embedding
        except Exception:
            return None

    async def capture_explicit(self, scope, message, *, authorize=None):
        candidates = await self.capture.extract(scope, message)
        if authorize:
            authorize()
        existing = [
            item for item in self.store.list(scope) if item.kind != "task_episode"
        ]
        embed_fn = self._get_embed_fn()
        resolved, conflicts = await asyncio.to_thread(
            resolve_memory_conflicts,
            existing,
            candidates,
            embed_fn=embed_fn,
        )
        self.last_conflicts = conflicts
        records = []
        for candidate in resolved:
            records.append(self.store.upsert(scope, candidate, authorize=authorize))
        if authorize:
            authorize()
        return records

    def list_page(self, scope, *, level=None, kind=None, q=None, limit=None, offset=0):
        query = (q or "").strip().casefold()
        records = [
            item
            for item in self.store.list(scope, kind)
            if item.kind != "task_episode"
            and (level is None or item.scope == level)
            and (not query or query in item.key.casefold() or query in item.value.casefold())
        ]
        records.sort(key=lambda item: (item.updated_at, item.id), reverse=True)
        page = records[offset:] if limit is None else records[offset : offset + limit]
        return {
            "memories": [item.model_dump() for item in page],
            "total": len(records),
            "limit": limit,
            "offset": offset,
        }

    def active_preferences(self, scope):
        return self.store.list(scope, "user_preference")[:5]

    def _rank_optional(self, goal: str, optional: list, now: float) -> list[str]:
        if not optional:
            return []
        goal_terms = _memory_terms(goal)
        embed_fn = self._get_embed_fn()
        goal_vec = None
        if embed_fn is not None and goal.strip():
            try:
                goal_vec = embed_fn(goal)
            except Exception:
                goal_vec = None

        scored: list[tuple[float, str]] = []
        for item in optional:
            text = f"{item.key}: {item.value}"
            item_terms = _memory_terms(text)
            overlap = goal_terms & item_terms
            lexical = len(overlap) / max(1, min(len(goal_terms), len(item_terms))) if overlap else 0.0
            recency = _recency_decay(item.updated_at, now)

            if goal_vec is not None and embed_fn is not None:
                try:
                    semantic = _cosine(goal_vec, embed_fn(text))
                except Exception:
                    semantic = 0.0
                if semantic < _MIN_SEMANTIC_RELEVANCE and lexical <= 0.0:
                    continue
                combined = 0.65 * semantic + 0.25 * lexical + 0.10 * recency
            else:
                if lexical <= 0.0:
                    continue
                combined = 0.80 * lexical + 0.20 * recency

            scored.append((combined, item.id))

        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [memory_id for _, memory_id in scored]

    async def recall(self, scope, goal, limit=None):
        limit = min(limit or self.settings.memory_recall_limit, self.settings.memory_recall_limit)
        records = [
            item
            for item in self.store.list(scope)
            if item.kind in {"user_preference", "project_fact"}
        ]
        if not records:
            return []

        # Deterministic pinning for explicit output format & language preferences.
        policy = [
            item
            for item in records
            if item.kind == "user_preference"
            and (
                (item.key == "output_format" and item.value.casefold() in {"markdown", "json"})
                or (item.key == "language" and len(item.value) <= 100)
            )
        ][:2]
        policy_ids = {item.id for item in policy}
        selected_ids = [item.id for item in policy][:limit]

        optional = [
            item for item in records if item.id not in policy_ids and len(item.value) <= 2000
        ]
        remaining = limit - len(selected_ids)
        if remaining > 0 and optional:
            now = time.time()
            ranked_ids = await asyncio.to_thread(self._rank_optional, goal, optional, now)
            selected_ids.extend(mid for mid in ranked_ids if mid not in selected_ids)

        # Re-read after scoring latency: deleted or updated memories cannot leak into a run.
        current = {item.id: item for item in self.store.list(scope)}
        original = {item.id: item for item in records}
        return [
            current[memory_id]
            for memory_id in selected_ids
            if memory_id in original
            and memory_id in current
            and current[memory_id].model_dump() == original[memory_id].model_dump()
        ][:limit]
