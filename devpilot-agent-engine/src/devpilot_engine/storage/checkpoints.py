"""Step-level workflow checkpoint persistence and crash-resume helpers."""

from __future__ import annotations

import json
import os
import time
import uuid
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from devpilot_engine.analysis.contracts import TaskScope
from devpilot_engine.analysis.scope import digest
from devpilot_engine.serialization import encode
from devpilot_engine.storage.database import database

RESUMABLE_EXECUTION_STATES = ("FAILED", "LOST")


@dataclass(frozen=True)
class CheckpointRecord:
    checkpoint_id: str
    execution_id: str
    task_id: str
    step_name: str
    step_order: int
    resume_key: str
    memory_fingerprint: str
    state: dict[str, Any]


def build_resume_key(
    scope: TaskScope,
    goal: str,
    *,
    config_version: str = "",
    knowledge_version: str | None = None,
    repository_ref: str | None = None,
) -> str:
    """Bind checkpoint eligibility strictly to tenant/project/user/session/goal/config/knowledge."""
    return digest(
        [
            scope.tenant_id,
            scope.project_id,
            scope.user_id,
            scope.session_id,
            goal.strip(),
            str(config_version or ""),
            str(knowledge_version or ""),
            str(repository_ref or ""),
        ]
    )


class MySqlCheckpointStore:
    """Lease-fenced MySQL store for step-level checkpoints in devpilot_engine."""

    def __init__(self, execution_id: str, guard: Any):
        self.execution_id = execution_id
        self.guard = guard

    def save(
        self,
        scope: TaskScope,
        step_name: str,
        step_order: int,
        resume_key: str,
        memory_fingerprint: str,
        state: dict[str, Any],
    ) -> str:
        self.guard.check()
        self.guard.require_scope(scope)
        checkpoint_id = "cp-" + str(uuid.uuid4())
        payload = encode(state).decode("utf-8")
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO m7_step_checkpoint(
                    checkpoint_id, execution_id, task_id, tenant_id, project_id, user_id,
                    session_id, step_name, step_order, resume_key, memory_fingerprint, state_json
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    checkpoint_id,
                    self.execution_id,
                    scope.task_id,
                    scope.tenant_id,
                    scope.project_id,
                    scope.user_id,
                    scope.session_id,
                    step_name,
                    int(step_order),
                    resume_key,
                    memory_fingerprint,
                    payload,
                ),
            )
            connection.commit()
        return checkpoint_id

    def load_latest(
        self,
        scope: TaskScope,
        resume_key: str,
        memory_fingerprint: str,
        current_execution_id: str,
    ) -> CheckpointRecord | None:
        self.guard.check()
        self.guard.require_scope(scope)
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT cp.checkpoint_id, cp.execution_id, cp.task_id, cp.step_name,
                          cp.step_order, cp.resume_key, cp.memory_fingerprint, cp.state_json
                   FROM m7_step_checkpoint cp
                   JOIN execution_job ej ON ej.execution_id = cp.execution_id
                   WHERE cp.tenant_id=%s AND cp.project_id=%s AND cp.user_id=%s
                     AND cp.session_id=%s AND cp.resume_key=%s AND cp.memory_fingerprint=%s
                     AND cp.execution_id <> %s AND ej.state IN ('FAILED', 'LOST')
                   ORDER BY cp.step_order DESC, cp.created_at DESC
                   LIMIT 1""",
                (
                    scope.tenant_id,
                    scope.project_id,
                    scope.user_id,
                    scope.session_id,
                    resume_key,
                    memory_fingerprint,
                    current_execution_id,
                ),
            )
            row = cursor.fetchone()
        if not row:
            return None
        return CheckpointRecord(
            checkpoint_id=row["checkpoint_id"],
            execution_id=row["execution_id"],
            task_id=row["task_id"],
            step_name=row["step_name"],
            step_order=int(row["step_order"]),
            resume_key=row["resume_key"],
            memory_fingerprint=row["memory_fingerprint"],
            state=json.loads(row["state_json"]),
        )


class InMemoryCheckpointStore:
    """In-memory checkpoint store with explicit execution-state gating and TTL pruning for tests."""

    def __init__(self, *, clock=time.time) -> None:
        self._records: list[tuple[TaskScope, CheckpointRecord, float]] = []
        self._execution_states: dict[str, str] = {}
        self._clock = clock

    def set_execution_state(self, execution_id: str, state: str) -> None:
        self._execution_states[execution_id] = state

    def save(
        self,
        scope: TaskScope,
        step_name: str,
        step_order: int,
        resume_key: str,
        memory_fingerprint: str,
        state: dict[str, Any],
    ) -> str:
        checkpoint_id = "cp-" + str(uuid.uuid4())
        record = CheckpointRecord(
            checkpoint_id=checkpoint_id,
            execution_id=scope.task_id,
            task_id=scope.task_id,
            step_name=step_name,
            step_order=int(step_order),
            resume_key=resume_key,
            memory_fingerprint=memory_fingerprint,
            state=deepcopy(state),
        )
        self._records.append((scope, record, float(self._clock())))
        return checkpoint_id

    def load_latest(
        self,
        scope: TaskScope,
        resume_key: str,
        memory_fingerprint: str,
        current_execution_id: str,
    ) -> CheckpointRecord | None:
        candidates = [
            rec
            for saved_scope, rec, _ in self._records
            if (
                saved_scope.tenant_id == scope.tenant_id
                and saved_scope.project_id == scope.project_id
                and saved_scope.user_id == scope.user_id
                and saved_scope.session_id == scope.session_id
                and rec.resume_key == resume_key
                and rec.memory_fingerprint == memory_fingerprint
                and rec.execution_id != current_execution_id
                and self._execution_states.get(rec.execution_id) in RESUMABLE_EXECUTION_STATES
            )
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda item: item.step_order, reverse=True)
        chosen = candidates[0]
        return CheckpointRecord(
            checkpoint_id=chosen.checkpoint_id,
            execution_id=chosen.execution_id,
            task_id=chosen.task_id,
            step_name=chosen.step_name,
            step_order=chosen.step_order,
            resume_key=chosen.resume_key,
            memory_fingerprint=chosen.memory_fingerprint,
            state=deepcopy(chosen.state),
        )

    def prune_expired(
        self,
        *,
        completed_retention_hours: int = 24,
        failed_retention_days: int = 7,
    ) -> int:
        now = float(self._clock())
        completed_cutoff = now - max(0, int(completed_retention_hours)) * 3600.0
        failed_cutoff = now - max(1, int(failed_retention_days)) * 86400.0
        kept: list[tuple[TaskScope, CheckpointRecord, float]] = []
        removed = 0
        for entry in self._records:
            _, rec, created_at = entry
            state = self._execution_states.get(rec.execution_id, "")
            expired_completed = state in ("SUCCEEDED", "CANCELLED") and created_at < completed_cutoff
            expired_stale = created_at < failed_cutoff
            if expired_completed or expired_stale:
                removed += 1
            else:
                kept.append(entry)
        self._records = kept
        return removed


def prune_expired_checkpoints(
    *,
    completed_retention_hours: int | None = None,
    failed_retention_days: int | None = None,
    batch_limit: int = 500,
) -> int:
    """Bounded batch cleanup of expired m7_step_checkpoint rows for the reaper worker."""
    completed_hours = max(
        0,
        int(
            completed_retention_hours
            if completed_retention_hours is not None
            else os.getenv("DEVPILOT_CHECKPOINT_COMPLETED_HOURS", "24")
        ),
    )
    failed_days = max(
        1,
        int(
            failed_retention_days
            if failed_retention_days is not None
            else os.getenv("DEVPILOT_CHECKPOINT_RETENTION_DAYS", "7")
        ),
    )
    limit = max(1, min(int(batch_limit), 2000))
    with database() as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT cp.checkpoint_id
               FROM m7_step_checkpoint cp
               LEFT JOIN execution_job ej ON ej.execution_id = cp.execution_id
               WHERE cp.created_at < TIMESTAMPADD(DAY, -%s, CURRENT_TIMESTAMP(6))
                  OR (
                      ej.state IN ('SUCCEEDED', 'CANCELLED')
                      AND cp.created_at < TIMESTAMPADD(HOUR, -%s, CURRENT_TIMESTAMP(6))
                  )
               ORDER BY cp.created_at ASC
               LIMIT %s""",
            (failed_days, completed_hours, limit),
        )
        ids = [row["checkpoint_id"] for row in cursor.fetchall()]
        if not ids:
            return 0
        placeholders = ",".join(["%s"] * len(ids))
        cursor.execute(
            f"DELETE FROM m7_step_checkpoint WHERE checkpoint_id IN ({placeholders})",
            tuple(ids),
        )
        deleted = int(cursor.rowcount or 0)
        connection.commit()
        return deleted
