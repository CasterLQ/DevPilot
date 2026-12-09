"""Scoped snapshots and staged native Agno memory records."""

import json
import os
import time

from agno.db.base import SessionType
from agno.db.mysql import MySQLDb
from agno.memory import MemoryManager
from sqlalchemy import URL, create_engine

from devpilot_engine.analysis.contracts import MemoryRecord
from devpilot_engine.analysis.memory.policies import reject_sensitive
from devpilot_engine.analysis.scope import digest
from devpilot_engine.storage.database import database
from devpilot_engine.storage.json_values import same_memory


class NativeDatabase:
    def __init__(self):
        url = URL.create(
            "mysql+pymysql",
            username=os.environ["DEVPILOT_DB_USER"],
            password=os.environ["DEVPILOT_DB_PASSWORD"],
            host=os.environ["DEVPILOT_DB_HOST"],
            port=int(os.getenv("DEVPILOT_DB_PORT", "3306")),
            database="devpilot_engine",
            query={"charset": "utf8mb4"},
        )
        self.engine = create_engine(url, pool_pre_ping=True, pool_size=4, max_overflow=4)
        self.db = MySQLDb(
            db_engine=self.engine,
            db_schema="devpilot_engine",
            create_schema=False,
            session_table="m3_sessions",
            runs_table="m3_runs",
            memory_table="m3_memories",
            versions_table="m3_versions",
        )

    def close(self):
        self.engine.dispose()


class MemoryStore:
    def __init__(self, db, execution_id, guard):
        self.manager = MemoryManager(db=db)
        self.execution_id = execution_id
        self.guard = guard

    @staticmethod
    def owner(scope, level):
        return digest(
            [scope.tenant_id, scope.user_id]
            if level == "user"
            else [scope.tenant_id, scope.user_id, scope.project_id]
        )

    def list(self, scope, kind=None):
        self.guard.require_scope(scope)
        values = {}
        owners = [self.owner(scope, level) for level in ("user", "project")]
        for owner in owners:
            for raw in self.manager.get_user_memories(user_id=owner) or []:
                item = MemoryRecord.model_validate(json.loads(raw.memory))
                if not item.expires_at or item.expires_at > time.time():
                    values[item.id] = item
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT memory_id,record_json,deleted FROM m3_memory_stage WHERE execution_id=%s AND owner_id IN (%s,%s)",
                (self.execution_id, *owners),
            )
            for row in cursor.fetchall():
                if row["deleted"]:
                    values.pop(row["memory_id"], None)
                else:
                    values[row["memory_id"]] = MemoryRecord.model_validate(
                        json.loads(row["record_json"])
                    )
        return sorted(
            (item for item in values.values() if kind is None or item.kind == kind),
            key=lambda item: item.updated_at,
            reverse=True,
        )

    def upsert(self, scope, candidate, *, authorize=None):
        self.guard.check()
        if authorize:
            authorize()
        reject_sensitive(candidate.model_dump_json())
        owner = self.owner(scope, candidate.scope)
        memory_id = digest([owner, candidate.kind, candidate.key])
        old = next((item for item in self.list(scope) if item.id == memory_id), None)
        if old is None:
            # Resource deletion retains a versioned tombstone so in-flight writes cannot resurrect it.
            with database() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT memory FROM m3_memories WHERE memory_id=%s AND user_id=%s",
                    (memory_id, owner),
                )
                raw = cursor.fetchone()
            if raw:
                old = MemoryRecord.model_validate(json.loads(json.loads(raw["memory"])))
        now = time.time()
        item = MemoryRecord(
            **candidate.model_dump(),
            id=memory_id,
            version=old.version + 1 if old else 1,
            created_at=old.created_at if old else now,
            updated_at=now,
        )
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO m3_memory_stage(execution_id,memory_id,owner_id,base_version,record_json)
                VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE record_json=VALUES(record_json),deleted=false""",
                (
                    self.execution_id,
                    memory_id,
                    owner,
                    old.version if old else 0,
                    item.model_dump_json(),
                ),
            )
            connection.commit()
        actual = next((value for value in self.list(scope) if value.id == memory_id), None)
        if not same_memory(actual, item):
            raise RuntimeError("Memory staged read-back failed")
        return actual

    def delete(self, scope, memory_id, *, authorize=None):
        self.guard.check()
        if authorize:
            authorize()
        item = next((value for value in self.list(scope) if value.id == memory_id), None)
        if item is None:
            return False
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO m3_memory_stage(execution_id,memory_id,owner_id,base_version,record_json,deleted)
                VALUES (%s,%s,%s,%s,%s,true) ON DUPLICATE KEY UPDATE deleted=true""",
                (
                    self.execution_id,
                    memory_id,
                    self.owner(scope, item.scope),
                    item.version,
                    item.model_dump_json(),
                ),
            )
            connection.commit()
        return True


def promote_memory(cursor, execution_id):
    cursor.execute(
        "SELECT * FROM m3_memory_stage WHERE execution_id=%s ORDER BY memory_id FOR UPDATE",
        (execution_id,),
    )
    for staged in cursor.fetchall():
        cursor.execute(
            "SELECT memory FROM m3_memories WHERE memory_id=%s FOR UPDATE", (staged["memory_id"],)
        )
        current = cursor.fetchone()
        version = (
            MemoryRecord.model_validate(json.loads(json.loads(current["memory"]))).version
            if current
            else 0
        )
        if version != staged["base_version"]:
            raise ValueError("MEMORY_VERSION_CONFLICT")
        if staged["deleted"]:
            cursor.execute(
                "DELETE FROM m3_memories WHERE memory_id=%s AND user_id=%s",
                (staged["memory_id"], staged["owner_id"]),
            )
        else:
            item = MemoryRecord.model_validate(json.loads(staged["record_json"]))
            cursor.execute(
                """INSERT INTO m3_memories(memory_id,memory,user_id,topics,created_at,updated_at)
                VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE memory=VALUES(memory),topics=VALUES(topics),updated_at=VALUES(updated_at)""",
                (
                    item.id,
                    json.dumps(item.model_dump_json()),
                    staged["owner_id"],
                    json.dumps([item.kind]),
                    int(item.created_at),
                    int(item.updated_at),
                ),
            )
            cursor.execute("SELECT memory FROM m3_memories WHERE memory_id=%s", (item.id,))
            if not same_memory(
                MemoryRecord.model_validate(json.loads(json.loads(cursor.fetchone()["memory"]))),
                item,
            ):
                raise RuntimeError("Native memory read-back failed")
    cursor.execute("DELETE FROM m3_memory_stage WHERE execution_id=%s", (execution_id,))


class Snapshots:
    def __init__(self, execution_id, guard):
        self.execution_id = execution_id
        self.guard = guard

    def save(self, scope, bundle):
        self.guard.require_scope(scope)
        self.guard.check()
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO m3_context_snapshot VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (
                    bundle.snapshot_ref,
                    self.execution_id,
                    scope.tenant_id,
                    scope.user_id,
                    scope.project_id,
                    bundle.memory_fingerprint,
                    bundle.model_dump_json(),
                ),
            )
            connection.commit()

    def load(self, scope, snapshot_ref):
        self.guard.require_scope(scope)
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT fingerprint,bundle FROM m3_context_snapshot WHERE snapshot_id=%s AND tenant_id=%s AND user_id=%s AND project_id=%s",
                (snapshot_ref, scope.tenant_id, scope.user_id, scope.project_id),
            )
            row = cursor.fetchone()
            return (row["fingerprint"], row["bundle"]) if row else None


def reconcile_native():
    with database() as connection, connection.cursor() as cursor:
        cursor.execute("""SELECT b.* FROM m3_native_binding b JOIN execution_job j ON j.execution_id=b.execution_id
            WHERE NOT b.application_committed AND b.reconciliation_state='PENDING'
            AND j.state IN ('FAILED','CANCELLED','LOST') LIMIT 20""")
        candidates = cursor.fetchall()
    if not candidates:
        return
    native = NativeDatabase()
    try:
        for binding in candidates:
            session = native.db.get_session(
                binding["native_session_id"],
                session_type=SessionType.WORKFLOW,
                user_id=binding["native_user_id"],
            )
            present = session is not None and any(
                run.run_id == binding["native_run_id"] for run in (session.runs or [])
            )
            with database() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE m3_native_binding SET reconciliation_state=%s WHERE execution_id=%s AND NOT application_committed",
                    ("NATIVE_ONLY" if present else "NO_NATIVE_RUN", binding["execution_id"]),
                )
                connection.commit()
    finally:
        native.close()
