"""Scoped storage/lease checks, executed inside the real engine image."""

import asyncio
import json
import os
import sys

from devpilot_engine.analysis.config import Settings
from devpilot_engine.analysis.context.contracts import ProtectedContext
from devpilot_engine.analysis.context.manager import ContextManager
from devpilot_engine.analysis.contracts import MemoryCandidate, TaskScope
from devpilot_engine.execution import ExecutionRepository, database
from devpilot_engine.runtime.guard import CallBudgetExceeded, ExecutionGuard
from devpilot_engine.runtime.resources import RuntimeKnowledge, resolve
from devpilot_engine.storage.analysis import MemoryStore, NativeDatabase, Snapshots
from devpilot_engine.worker import authorize

os.environ["DEVPILOT_LEASE_SECONDS"] = "90"
repository = ExecutionRepository()
lease = repository.claim(sys.argv[1], "m3-storage-probe")
assert lease and repository.start(lease)
command = json.loads(lease["command_json"])
scope = TaskScope(
    tenant_id=command["tenant_id"],
    user_id=command["payload"]["requested_by"],
    project_id=command["project_id"],
    session_id="probe",
    task_id=command["execution_id"],
)
guard = ExecutionGuard(command, lease, repository, authorize, provider="mock", max_calls=1)
native = NativeDatabase()
store = MemoryStore(native.db, lease["execution_id"], guard)
records = store.list(scope)
preference = next(item for item in records if item.key == "output_format")
assert preference.value == "Markdown"
try:
    store.list(scope.model_copy(update={"tenant_id": "another-tenant"}))
    raise AssertionError("Foreign tenant scope accepted")
except ValueError:
    pass
registered = resolve(command)
settings = Settings(
    workspace_root=registered["workspace"],
    knowledge_dir=registered["docs"],
    vector_dir=registered["vectors"],
    execution_guard=guard.admit,
    provider_recorder=guard.record,
)
contexts = ContextManager(settings, store, Snapshots(lease["execution_id"], guard))
bundle = asyncio.run(
    contexts.prepare(
        scope, "Probe", ProtectedContext(goal="M3 snapshot probe"), memories=[preference]
    )
)
assert asyncio.run(contexts.rebuild(scope, bundle.snapshot_ref)).snapshot_ref == bundle.snapshot_ref
candidate = MemoryCandidate(
    **{
        key: value
        for key, value in preference.model_dump().items()
        if key in MemoryCandidate.model_fields
    }
)
store.upsert(scope, candidate.model_copy(update={"value": "JSON"}))
for action in (lambda: None, lambda: store.delete(scope, preference.id)):
    action()
    try:
        asyncio.run(contexts.rebuild(scope, bundle.snapshot_ref))
        raise AssertionError("Changed memory did not invalidate snapshot")
    except ValueError:
        pass
knowledge = RuntimeKnowledge(registered, command["tenant_id"], command["project_id"])
assert knowledge.search("DevPilot 架构")
guard.knowledge = knowledge
with database() as connection, connection.cursor() as cursor:
    cursor.execute(
        "UPDATE m3_document SET enabled=false WHERE tenant_id=%s AND project_id=%s",
        (scope.tenant_id, scope.project_id),
    )
    connection.commit()
try:
    try:
        guard.admit("Probe")
        raise AssertionError("Revoked evidence reached model admission")
    except ValueError:
        pass
finally:
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE m3_document SET enabled=true WHERE tenant_id=%s AND project_id=%s",
            (scope.tenant_id, scope.project_id),
        )
        connection.commit()
guard.admit("Probe")
try:
    guard.admit("Probe")
    raise AssertionError("Persisted model limit was bypassed")
except CallBudgetExceeded:
    pass
for index in range(115):
    repository.emit(
        lease,
        "stage_changed",
        {"stage": "PaginationProbe", "status": "running", "summary": str(index)},
    )
with database() as connection, connection.cursor() as cursor:
    cursor.execute(
        "SELECT wire FROM engine_event WHERE execution_id=%s ORDER BY sequence DESC LIMIT 1",
        (lease["execution_id"],),
    )
    last_event = json.loads(cursor.fetchone()["wire"])
    connection.commit()
print(
    json.dumps(
        {
            "execution_id": lease["execution_id"],
            "snapshot_ref": bundle.snapshot_ref,
            "last_event": last_event,
            "storage_scope_snapshot_revocation_and_call_cap": True,
        }
    ),
    flush=True,
)
native.close()
