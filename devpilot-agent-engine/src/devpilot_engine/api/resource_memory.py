"""Explicit user memory mutations using the same native records as the workflow."""

import json
import time
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field

from devpilot_engine.analysis.contracts import MemoryCandidate, MemoryRecord, TaskScope
from devpilot_engine.analysis.memory.policies import reject_sensitive
from devpilot_engine.analysis.scope import digest
from devpilot_engine.serialization import encode
from devpilot_engine.storage.analysis import MemoryStore
from devpilot_engine.storage.database import database


def decode(value):
    while isinstance(value, str):
        value = json.loads(value)
    return MemoryRecord.model_validate(value)


def owners(scope):
    task_scope = TaskScope(
        tenant_id=scope["tenant_id"],
        user_id=scope["user_id"],
        project_id=scope["project_id"],
        session_id="resource",
        task_id="resource",
    )
    return [MemoryStore.owner(task_scope, level) for level in ("user", "project")]


def listing(scope, limit=20, offset=0):
    with database() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT memory FROM m3_memories WHERE user_id IN (%s,%s)", tuple(owners(scope))
        )
        items = [decode(row["memory"]) for row in cursor.fetchall()]
    items = sorted(
        (item for item in items if item.expires_at is None or item.expires_at > time.time()),
        key=lambda x: (-x.updated_at, x.id),
    )
    return {
        "items": [x.model_dump() for x in items[offset : offset + limit]],
        "total": len(items),
        "limit": limit,
        "offset": offset,
    }


class Mutation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
    memory_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    expected_version: int | None = Field(default=None, ge=1)
    kind: str | None = None
    key: str | None = None
    value: str | None = None
    scope: str | None = None
    source_quote: str = Field(default="", max_length=2000)


def mutate(scope, data, delete=False):
    body = Mutation.model_validate(data)
    fingerprint = sha256(encode({"delete": delete, **data})).hexdigest()
    owner_ids = owners(scope)
    candidate = None
    if not delete:
        candidate = MemoryCandidate(
            kind=body.kind,
            key=body.key,
            value=body.value,
            scope=body.scope,
            source_type="user_explicit",
            source_ref="request:" + body.request_id,
            source_quote=body.source_quote,
        )
        if candidate.kind == "task_episode":
            raise ValueError("EXPLICIT_FACT_REQUIRED")
        reject_sensitive(candidate.model_dump_json())
    memory_id = body.memory_id
    if candidate:
        owner = owner_ids[0 if candidate.scope == "user" else 1]
        calculated = digest([owner, candidate.kind, candidate.key])
        if memory_id and memory_id != calculated:
            raise ValueError("MEMORY_IDENTITY_CHANGED")
        memory_id = calculated
    if memory_id is None:
        raise ValueError("MEMORY_ID_REQUIRED")
    with database() as conn, conn.cursor() as cursor:
        lock = "mem-" + memory_id[:50]
        cursor.execute("SELECT GET_LOCK(%s,5) AS acquired", (lock,))
        if cursor.fetchone()["acquired"] != 1:
            raise ValueError("MEMORY_REQUEST_BUSY")
        try:
            cursor.execute(
                "SELECT * FROM m4_memory_request WHERE tenant_id=%s AND user_id=%s AND project_id=%s AND request_id=%s",
                (scope["tenant_id"], scope["user_id"], scope["project_id"], body.request_id),
            )
            replay = cursor.fetchone()
            if replay:
                if replay["request_hash"] != fingerprint:
                    raise ValueError("MEMORY_REQUEST_CONFLICT")
                return json.loads(replay["response_json"])
            cursor.execute(
                "SELECT memory,user_id FROM m3_memories WHERE memory_id=%s FOR UPDATE", (memory_id,)
            )
            row = cursor.fetchone()
            if row and row["user_id"] not in owner_ids:
                raise ValueError("MEMORY_NOT_FOUND")
            current = decode(row["memory"]) if row else None
            expired = (
                current and current.expires_at is not None and current.expires_at <= time.time()
            )
            if body.memory_id and (not current or expired):
                raise ValueError("MEMORY_NOT_FOUND")
            if body.memory_id and current.kind == "task_episode":
                raise ValueError("EXPLICIT_FACT_REQUIRED")
            if body.memory_id and current.version != body.expected_version:
                raise ValueError("MEMORY_VERSION_CONFLICT")
            if not body.memory_id and current and not expired:
                raise ValueError("MEMORY_EXISTS")
            now = time.time()
            if delete:
                item = current.model_copy(
                    update={
                        "expires_at": now - 1,
                        "updated_at": now,
                        "version": current.version + 1,
                    }
                )
                owner = row["user_id"]
                result = {"deleted": True, "memory_id": memory_id, "version": item.version}
            else:
                item = MemoryRecord(
                    **candidate.model_dump(),
                    id=memory_id,
                    version=current.version + 1 if current else 1,
                    created_at=current.created_at if current else now,
                    updated_at=now,
                )
                result = item.model_dump()
            cursor.execute(
                "INSERT INTO m3_memories(memory_id,memory,user_id,topics,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE memory=VALUES(memory),topics=VALUES(topics),updated_at=VALUES(updated_at)",
                (
                    memory_id,
                    json.dumps(item.model_dump_json()),
                    owner,
                    json.dumps([item.kind]),
                    int(item.created_at),
                    int(item.updated_at),
                ),
            )
            cursor.execute(
                "INSERT INTO m4_memory_request VALUES (%s,%s,%s,%s,%s,%s)",
                (
                    scope["tenant_id"],
                    scope["user_id"],
                    scope["project_id"],
                    body.request_id,
                    fingerprint,
                    json.dumps(result),
                ),
            )
            conn.commit()
            return result
        finally:
            cursor.execute("SELECT RELEASE_LOCK(%s)", (lock,))
