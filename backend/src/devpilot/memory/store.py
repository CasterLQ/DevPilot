import time

from agno.memory import MemoryManager, UserMemory

from devpilot.contracts import MemoryRecord
from devpilot.memory.policies import reject_sensitive
from devpilot.scope import digest


class MemoryStore:
    def __init__(self, db):
        self.manager = MemoryManager(db=db)

    @staticmethod
    def owner(scope, level):
        return digest(
            ["user", scope.user_id]
            if level == "user"
            else ["project", scope.user_id, scope.project_id]
        )

    def list(self, scope, kind=None):
        records = []
        for level in ("user", "project"):
            for raw in self.manager.get_user_memories(user_id=self.owner(scope, level)) or []:
                try:
                    item = MemoryRecord.model_validate_json(raw.memory)
                except ValueError:
                    continue
                if (
                    item.scope == level
                    and (not item.expires_at or item.expires_at > time.time())
                    and (kind is None or kind == item.kind)
                ):
                    records.append(item)
        return sorted(records, key=lambda x: x.updated_at, reverse=True)

    def upsert(self, scope, candidate, *, authorize=None):
        reject_sensitive(candidate.model_dump_json())
        owner = self.owner(scope, candidate.scope)
        memory_id = digest([owner, candidate.kind, candidate.key])
        old = next((x for x in self.list(scope) if x.id == memory_id), None)
        now = time.time()
        item = MemoryRecord(
            **candidate.model_dump(),
            id=memory_id,
            version=old.version + 1 if old else 1,
            created_at=old.created_at if old else now,
            updated_at=now,
        )
        if authorize:
            authorize()
        self.manager.add_user_memory(
            UserMemory(memory=item.model_dump_json(), memory_id=memory_id, topics=[candidate.kind]),
            user_id=owner,
        )
        # Native SDK can swallow storage errors; verify write before claiming success.
        actual = self.manager.get_user_memory(memory_id, user_id=owner)
        if not actual or actual.memory != item.model_dump_json():
            raise RuntimeError("Memory persistence verification failed")
        return item

    def delete(self, scope, memory_id, *, authorize=None):
        item = next((x for x in self.list(scope) if x.id == memory_id), None)
        if not item:
            return False
        owner = self.owner(scope, item.scope)
        if authorize:
            authorize()
        self.manager.delete_user_memory(memory_id, user_id=owner)
        if self.manager.get_user_memory(memory_id, user_id=owner):
            raise RuntimeError("Memory deletion verification failed")
        return True
