import asyncio

from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager, UserMemory

from devpilot.memory.policies import MemoryCapture
from devpilot.memory.store import MemoryStore


class MemoryService:
    def __init__(self, settings):
        settings.db_file.parent.mkdir(parents=True, exist_ok=True)
        self.store = MemoryStore(SqliteDb(db_file=str(settings.db_file)))
        self.capture = MemoryCapture(settings)
        self.settings = settings

    async def capture_explicit(self, scope, message, *, authorize=None):
        candidates = await self.capture.extract(scope, message)
        if authorize:
            authorize()
        records = []
        for candidate in candidates:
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
        # P1.1 bounded explicit preferences; task relevance selection comes in P1.2.
        return self.store.list(scope, "user_preference")[:5]

    async def recall(self, scope, goal, limit=None):
        from devpilot.models import make_model

        limit = min(limit or self.settings.memory_recall_limit, self.settings.memory_recall_limit)
        records = self.store.list(scope)
        # Supported report format is an explicit user instruction applicable to
        # every analysis result, not a fact whose relevance an LLM may discard.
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
        user_candidates = (
            policy
            + [
                item
                for item in records
                if item.kind == "user_preference" and item.id not in policy_ids
            ][: 10 - len(policy)]
        )
        candidates = (
            user_candidates + [item for item in records if item.kind == "project_fact"][:10]
        )
        if not candidates:
            return []
        selected_ids = [item.id for item in policy][:limit]
        # All remaining candidates are scoped before the semantic selection model.
        projection = MemoryManager(db=InMemoryDb(), model=make_model(self.settings, "MemorySearch"))
        optional = [
            item for item in candidates if item.id not in policy_ids and len(item.value) <= 1000
        ]
        for item in optional:
            projection.add_user_memory(
                UserMemory(memory=f"{item.key}: {item.value}", memory_id=item.id),
                user_id=item.kind,
            )
        for kind in ("user_preference", "project_fact"):
            if len(selected_ids) >= limit:
                break
            if not any(item.kind == kind for item in optional):
                continue
            found = await asyncio.to_thread(
                projection.search_user_memories,
                query=goal,
                limit=limit - len(selected_ids),
                retrieval_method="agentic",
                user_id=kind,
            )
            selected_ids.extend(
                item.memory_id for item in found if item.memory_id not in selected_ids
            )
        # Re-read after model latency: deleted or updated memories cannot leak into a run.
        current = {item.id: item for item in self.store.list(scope)}
        original = {item.id: item for item in candidates}
        return [
            current[memory_id]
            for memory_id in selected_ids
            if memory_id in original
            and memory_id in current
            and current[memory_id].model_dump() == original[memory_id].model_dump()
        ][:limit]
