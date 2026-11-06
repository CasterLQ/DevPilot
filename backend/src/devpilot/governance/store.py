"""SQLite action snapshots, fencing records, and native attempt bindings.

This store never starts a workflow or writes to an external service. Native
approval decisions remain in Agno's table; dp_action_guards is the authority
for permission to dispatch a future operation.
"""

import hashlib
import json
import math
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from devpilot.contracts import TaskScope
from devpilot.governance.contracts import ConflictError, NotFoundError


def canonical_json(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def content_hash(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


class GovernanceStore:
    def __init__(self, path: Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect(immediate=True) as conn:
            # Keep P1's seven-column layout intact, including positional callers.
            conn.execute(
                "CREATE TABLE IF NOT EXISTS dp_tasks (task_id TEXT PRIMARY KEY,"
                "user_id TEXT NOT NULL,project_id TEXT NOT NULL,session_id TEXT NOT NULL,"
                "status TEXT NOT NULL,outcome TEXT,started_at REAL NOT NULL)"
            )
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_task_runs (
                task_id TEXT NOT NULL,attempt_no INTEGER NOT NULL CHECK(attempt_no > 0),
                workflow_id TEXT NOT NULL,native_session_id TEXT NOT NULL,
                native_run_id TEXT NOT NULL UNIQUE,purpose TEXT NOT NULL,
                PRIMARY KEY(task_id,attempt_no))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_actions (
                action_id TEXT PRIMARY KEY,task_id TEXT NOT NULL UNIQUE,
                user_id TEXT NOT NULL,project_id TEXT NOT NULL,session_id TEXT NOT NULL,
                version INTEGER NOT NULL CHECK(version > 0),approval_id TEXT NOT NULL UNIQUE,
                operation_id TEXT NOT NULL UNIQUE,source_task_id TEXT NOT NULL,
                source_run_id TEXT NOT NULL,source_report_hash TEXT NOT NULL,
                payload TEXT NOT NULL,content_hash TEXT NOT NULL,expires_at REAL NOT NULL,
                created_at REAL NOT NULL,request_key TEXT NOT NULL,request_hash TEXT NOT NULL,
                supersedes_action_id TEXT UNIQUE,
                native_init_state TEXT NOT NULL DEFAULT 'new'
                    CHECK(native_init_state IN ('new','initializing','paused','failed')),
                UNIQUE(user_id,project_id,request_key))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_action_guards (
                approval_id TEXT PRIMARY KEY,action_id TEXT NOT NULL UNIQUE,
                action_version INTEGER NOT NULL,action_hash TEXT NOT NULL,
                requester_id TEXT NOT NULL,approver_id TEXT,project_id TEXT NOT NULL,
                expires_at REAL NOT NULL,authorization_version INTEGER NOT NULL DEFAULT 0,
                state TEXT NOT NULL DEFAULT 'pending'
                    CHECK(state IN ('pending','ready','rejected','expired','revoked','consumed')),
                version INTEGER NOT NULL DEFAULT 1,created_at REAL NOT NULL,updated_at REAL NOT NULL)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_operations (
                operation_id TEXT PRIMARY KEY,action_id TEXT NOT NULL UNIQUE,
                action_version INTEGER NOT NULL,action_hash TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'prepared'
                    CHECK(state IN ('prepared','dispatching','succeeded','failed','unknown')),
                created_at REAL NOT NULL,updated_at REAL NOT NULL)""")
            conn.execute(
                "INSERT INTO dp_task_runs "
                "(task_id,attempt_no,workflow_id,native_session_id,native_run_id,purpose) "
                "SELECT task_id,1,'devpilot-analysis',session_id,task_id,'analysis' FROM dp_tasks t "
                "WHERE NOT EXISTS (SELECT 1 FROM dp_task_runs r WHERE r.task_id=t.task_id) "
                "AND NOT EXISTS (SELECT 1 FROM dp_actions a WHERE a.task_id=t.task_id)"
            )

    @contextmanager
    def connect(self, immediate=False):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _source(source):
        if not isinstance(source, dict) or set(source) != {"task_id", "run_id", "report_hash"}:
            raise ValueError("Invalid action source")
        if any(
            not isinstance(value, str) or not 1 <= len(value) <= 256 for value in source.values()
        ):
            raise ValueError("Invalid action source")
        return dict(source)

    @staticmethod
    def _payload(payload):
        if not isinstance(payload, dict) or set(payload) != {
            "repository",
            "title",
            "body",
            "evidence",
            "risk",
        }:
            raise ValueError("Invalid action payload")
        for name, limit in (("title", 250), ("body", 20000), ("risk", 1000)):
            value = payload[name]
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                raise ValueError("Invalid action payload")
        if (
            not isinstance(payload["repository"], str)
            or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", payload["repository"]
            )
            or payload["repository"].split("/")[1] in {".", ".."}
        ):
            raise ValueError("Invalid action repository")
        evidence = payload["evidence"]
        if (
            not isinstance(evidence, list)
            or not 1 <= len(evidence) <= 25
            or any(
                not isinstance(item, str) or not item.strip() or len(item) > 2000
                for item in evidence
            )
        ):
            raise ValueError("Invalid action evidence")
        if "<!-- devpilot-operation:" in payload["body"]:
            raise ValueError("Operation markers are assigned by the server")
        return json.loads(canonical_json(payload))

    @staticmethod
    def _request_key(request_key):
        if not isinstance(request_key, str) or not request_key.strip() or len(request_key) > 256:
            raise ValueError("Invalid request key")

    def _expiry(self, expires_at):
        if isinstance(expires_at, bool) or not isinstance(expires_at, (int, float)):
            raise ValueError("Invalid action expiry")
        if not math.isfinite(expires_at) or expires_at <= self.clock():
            raise ValueError("Action expiry must be in the future")

    @staticmethod
    def _action(row):
        if row is None:
            raise NotFoundError("Action not found")
        value = dict(row)
        value["id"] = value["action_id"]
        value["payload"] = json.loads(value["payload"])
        return value

    def _existing(self, conn, scope, request_key, request_hash):
        row = conn.execute(
            "SELECT * FROM dp_actions WHERE user_id=? AND project_id=? AND request_key=?",
            (scope.user_id, scope.project_id, request_key),
        ).fetchone()
        if row is None:
            return None
        if row["request_hash"] != request_hash:
            raise ConflictError("Request key already refers to a different request")
        return self._action(row)

    def _insert_action(
        self,
        conn,
        scope,
        source,
        payload,
        request_key,
        request_hash,
        expires_at,
        version=1,
        supersedes_action_id=None,
    ):
        now = self.clock()
        action_id, approval_id, operation_id = (str(uuid4()) for _ in range(3))
        payload = dict(
            payload, body=f"{payload['body']}\n\n<!-- devpilot-operation:{operation_id} -->"
        )
        hashed = content_hash(payload)
        data = dict(
            action_id=action_id,
            task_id=scope.task_id,
            user_id=scope.user_id,
            project_id=scope.project_id,
            session_id=scope.session_id,
            version=version,
            approval_id=approval_id,
            operation_id=operation_id,
            source_task_id=source["task_id"],
            source_run_id=source["run_id"],
            source_report_hash=source["report_hash"],
            payload=canonical_json(payload),
            content_hash=hashed,
            expires_at=expires_at,
            created_at=now,
            request_key=request_key,
            request_hash=request_hash,
            supersedes_action_id=supersedes_action_id,
            native_init_state="new",
        )
        conn.execute(
            f"INSERT INTO dp_actions ({','.join(data)}) VALUES ({','.join('?' for _ in data)})",
            tuple(data.values()),
        )
        conn.execute(
            "INSERT INTO dp_action_guards (approval_id,action_id,action_version,action_hash,"
            "requester_id,project_id,expires_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                approval_id,
                action_id,
                version,
                hashed,
                scope.user_id,
                scope.project_id,
                expires_at,
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO dp_operations (operation_id,action_id,action_version,action_hash,"
            "created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (operation_id, action_id, version, hashed, now, now),
        )
        return self.get_action(action_id, conn=conn)

    def create_action(
        self, scope: TaskScope, source: dict, payload: dict, request_key: str, expires_at: float
    ) -> dict:
        source, payload = self._source(source), self._payload(payload)
        self._request_key(request_key)
        request_hash = content_hash({"source": source, "payload": payload})
        with self.connect(immediate=True) as conn:
            existing = self._existing(conn, scope, request_key, request_hash)
            if existing:
                return existing
            self._expiry(expires_at)
            try:
                return self._insert_action(
                    conn, scope, source, payload, request_key, request_hash, expires_at
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Task already belongs to another action") from exc

    def revise_action(self, action_id, payload, expected_version, request_key):
        payload = self._payload(payload)
        self._request_key(request_key)
        with self.connect(immediate=True) as conn:
            old = self.get_action(action_id, conn=conn)
            scope = TaskScope(
                user_id=old["user_id"],
                project_id=old["project_id"],
                session_id=old["session_id"],
                task_id=str(uuid4()),
            )
            source = dict(
                task_id=old["source_task_id"],
                run_id=old["source_run_id"],
                report_hash=old["source_report_hash"],
            )
            request_hash = content_hash(
                {"source": source, "payload": payload, "supersedes_action_id": action_id}
            )
            existing = self._existing(conn, scope, request_key, request_hash)
            if existing:
                return existing
            if isinstance(expected_version, bool) or expected_version != old["version"]:
                raise ConflictError("Action version changed")
            guard = self.get_guard(old["approval_id"], conn=conn)
            if guard["state"] == "consumed":
                raise ConflictError("Consumed action cannot be revised")
            self._expiry(old["expires_at"])
            if conn.execute(
                "SELECT 1 FROM dp_actions WHERE supersedes_action_id=?", (action_id,)
            ).fetchone():
                raise ConflictError("Action already has a newer version")
            conn.execute(
                "UPDATE dp_action_guards SET state='revoked',version=version+1,updated_at=? "
                "WHERE approval_id=? AND state IN ('pending','ready')",
                (self.clock(), old["approval_id"]),
            )
            return self._insert_action(
                conn,
                scope,
                source,
                payload,
                request_key,
                request_hash,
                old["expires_at"],
                version=old["version"] + 1,
                supersedes_action_id=action_id,
            )

    def get_action(self, action_id, conn=None):
        if conn is None:
            with self.connect() as conn:
                return self.get_action(action_id, conn=conn)
        return self._action(
            conn.execute("SELECT * FROM dp_actions WHERE action_id=?", (action_id,)).fetchone()
        )

    def get_guard(self, approval_id, conn=None):
        if conn is None:
            with self.connect() as conn:
                return self.get_guard(approval_id, conn=conn)
        row = conn.execute(
            "SELECT * FROM dp_action_guards WHERE approval_id=?", (approval_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("Approval guard not found")
        return dict(row)

    def get_approval(self, approval_id, conn=None):
        """Read the native decision; this method does not create an approval."""
        if conn is None:
            with self.connect() as conn:
                return self.get_approval(approval_id, conn=conn)
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='agno_approvals'"
        ).fetchone()
        row = (
            conn.execute("SELECT * FROM agno_approvals WHERE id=?", (approval_id,)).fetchone()
            if exists
            else None
        )
        if row is None:
            raise NotFoundError("Native approval not found")
        value = dict(row)
        for name in ("tool_args", "requirements", "context", "resolution_data"):
            if isinstance(value.get(name), str):
                value[name] = json.loads(value[name])
        return value

    def list_actions(self, project_id, owner_id=None):
        with self.connect() as conn:
            query = "SELECT * FROM dp_actions WHERE project_id=?"
            params = [project_id]
            if owner_id is not None:
                query += " AND user_id=?"
                params.append(owner_id)
            return [
                self._action(row)
                for row in conn.execute(query + " ORDER BY created_at,action_id", params)
            ]

    def register_run(self, scope, workflow_id, run_id, session_id, attempt_no=1):
        if isinstance(attempt_no, bool) or not isinstance(attempt_no, int) or attempt_no < 1:
            raise ValueError("Attempt number must be a positive integer")
        if session_id != scope.session_id or not workflow_id or not run_id:
            raise ValueError("Native run scope mismatch")
        with self.connect(immediate=True) as conn:
            task = conn.execute(
                "SELECT * FROM dp_tasks WHERE task_id=?", (scope.task_id,)
            ).fetchone()
            if task and (task["user_id"], task["project_id"], task["session_id"]) != (
                scope.user_id,
                scope.project_id,
                scope.session_id,
            ):
                raise ConflictError("Task scope mismatch")
            action = conn.execute(
                "SELECT * FROM dp_actions WHERE task_id=?", (scope.task_id,)
            ).fetchone()
            if action and (action["user_id"], action["project_id"], action["session_id"]) != (
                scope.user_id,
                scope.project_id,
                scope.session_id,
            ):
                raise ConflictError("Task scope mismatch")
            row = conn.execute(
                "SELECT * FROM dp_task_runs WHERE task_id=? AND attempt_no=?",
                (scope.task_id, attempt_no),
            ).fetchone()
            if row:
                if (row["workflow_id"], row["native_run_id"], row["native_session_id"]) == (
                    workflow_id,
                    run_id,
                    session_id,
                ):
                    return dict(row)
                raise ConflictError("Attempt already refers to another native run")
            try:
                conn.execute(
                    "INSERT INTO dp_task_runs (task_id,attempt_no,workflow_id,native_session_id,"
                    "native_run_id,purpose) VALUES (?,?,?,?,?,?)",
                    (
                        scope.task_id,
                        attempt_no,
                        workflow_id,
                        session_id,
                        run_id,
                        "analysis" if workflow_id == "devpilot-analysis" else "publish",
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Native run already belongs to another task") from exc
            return self.current_run(scope.task_id, conn=conn)

    def current_run(self, task_id, conn=None):
        if conn is None:
            with self.connect() as conn:
                return self.current_run(task_id, conn=conn)
        row = conn.execute(
            "SELECT * FROM dp_task_runs WHERE task_id=? ORDER BY attempt_no DESC LIMIT 1",
            (task_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("Native run binding not found")
        return dict(row)

    def claim_initialization(self, action_id):
        with self.connect(immediate=True) as conn:
            self.get_action(action_id, conn=conn)
            return (
                conn.execute(
                    "UPDATE dp_actions SET native_init_state='initializing' "
                    "WHERE action_id=? AND native_init_state='new'",
                    (action_id,),
                ).rowcount
                == 1
            )

    def set_initialization_state(self, action_id, state, conn=None):
        if state not in {"paused", "failed"}:
            raise ValueError("Invalid initialization result")
        if conn is None:
            with self.connect(immediate=True) as conn:
                return self.set_initialization_state(action_id, state, conn=conn)
        action = self.get_action(action_id, conn=conn)
        if action["native_init_state"] == state:
            return
        if action["native_init_state"] != "initializing":
            raise ConflictError("Initialization state changed")
        conn.execute(
            "UPDATE dp_actions SET native_init_state=? WHERE action_id=?", (state, action_id)
        )
