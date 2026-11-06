"""Durable worker claims and single-use dispatch fencing for one approved action."""

import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from uuid import uuid4

from devpilot.auth.contracts import AuthenticationError, AuthorizationError, Principal
from devpilot.auth.policy import Policy
from devpilot.auth.service import AuthService
from devpilot.governance.contracts import ConflictError, NotFoundError
from devpilot.governance.store import GovernanceStore, content_hash
from devpilot.observability import TaskTraceEvent


@dataclass(frozen=True)
class ServiceActor:
    worker_id: str


class ExecutionStore(GovernanceStore):
    def __init__(self, path, clock=time.time):
        super().__init__(path, clock=clock)
        self.auth = AuthService(path, clock=clock)
        self.policy = Policy(self.auth)
        with self.connect(immediate=True) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_worker_claims (
                task_id TEXT PRIMARY KEY, worker_id TEXT NOT NULL, claim_id TEXT NOT NULL,
                lease_expires_at REAL NOT NULL, version INTEGER NOT NULL DEFAULT 1)""")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(dp_worker_claims)")}
            for name, kind in (("native_run_id", "TEXT"), ("attempt_no", "INTEGER")):
                if name not in columns:
                    conn.execute(f"ALTER TABLE dp_worker_claims ADD COLUMN {name} {kind}")
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_dispatch_permits (
                operation_id TEXT PRIMARY KEY, claim_id TEXT NOT NULL,
                token_digest TEXT NOT NULL, expires_at REAL NOT NULL)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_task_control (
                task_id TEXT PRIMARY KEY, cancel_requested INTEGER NOT NULL DEFAULT 0,
                requested_at REAL, requested_by TEXT)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_operation_results (
                operation_id TEXT PRIMARY KEY, issue_number INTEGER, issue_url TEXT,
                verified_at REAL, error_code TEXT, late_cancel INTEGER NOT NULL DEFAULT 0)""")

    def operation(self, operation_id, conn=None):
        if conn is None:
            with self.connect() as conn:
                return self.operation(operation_id, conn)
        row = conn.execute(
            "SELECT * FROM dp_operations WHERE operation_id=?", (operation_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("Operation not found")
        result = conn.execute(
            "SELECT * FROM dp_operation_results WHERE operation_id=?", (operation_id,)
        ).fetchone()
        return dict(row) | {"result": dict(result) if result else None}

    def action_by_task(self, task_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM dp_actions WHERE task_id=?", (task_id,)).fetchone()
            return self._action(row)

    def claim(self, actor: ServiceActor, task_id, lease_seconds=60):
        if not isinstance(actor, ServiceActor) or not actor.worker_id or lease_seconds <= 0:
            raise ValueError("Invalid service claim")
        with self.connect(immediate=True) as conn:
            row = conn.execute("SELECT 1 FROM dp_actions WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                raise NotFoundError("Task not found")
            current = conn.execute(
                "SELECT * FROM dp_worker_claims WHERE task_id=?", (task_id,)
            ).fetchone()
            if current and current["lease_expires_at"] > self.clock():
                return None
            claim_id = str(uuid4())
            binding = self.current_run(task_id, conn)
            conn.execute(
                "INSERT INTO dp_worker_claims(task_id,worker_id,claim_id,lease_expires_at,native_run_id,attempt_no) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET "
                "worker_id=excluded.worker_id,claim_id=excluded.claim_id,"
                "lease_expires_at=excluded.lease_expires_at,version=version+1,"
                "native_run_id=excluded.native_run_id,attempt_no=excluded.attempt_no",
                (
                    task_id,
                    actor.worker_id,
                    claim_id,
                    self.clock() + lease_seconds,
                    binding["native_run_id"],
                    binding["attempt_no"],
                ),
            )
            action = self.action_by_task(task_id)
            self._audit(
                conn,
                action,
                "worker_claim_acquired",
                {
                    "actor_type": "service",
                    "actor_id": actor.worker_id,
                    "claim_id": claim_id,
                    "lease_expires_at": self.clock() + lease_seconds,
                    "replaces_expired_claim": bool(current),
                },
            )
            return claim_id

    def _claim_matches_run(self, claim, action, conn):
        binding = self.current_run(action["task_id"], conn)
        return bool(
            claim
            and binding
            and claim["native_run_id"] == binding["native_run_id"]
            and claim["attempt_no"] == binding["attempt_no"]
        )

    def _audit(self, conn, action, event_type, summary):
        binding = self.current_run(action["task_id"], conn)
        event = TaskTraceEvent(
            user_id=action["user_id"],
            project_id=action["project_id"],
            task_id=action["task_id"],
            session_id=binding["native_session_id"],
            run_id=binding["native_run_id"],
            workflow_id=binding["workflow_id"],
            attempt_no=binding["attempt_no"],
            stage="Writer",
            event_type=event_type,
            status="succeeded",
            summary={
                "action_id": action["action_id"],
                "approval_id": action["approval_id"],
                "operation_id": action["operation_id"],
                "action_hash": action["content_hash"],
                "task_completed": False,
            }
            | summary,
        )
        conn.execute(
            "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
            (event.event_id, action["task_id"], json.dumps(event.model_dump(), ensure_ascii=False)),
        )

    def release(self, actor: ServiceActor, task_id, claim_id):
        with self.connect(immediate=True) as conn:
            changed = conn.execute(
                "DELETE FROM dp_worker_claims WHERE task_id=? AND claim_id=? AND worker_id=?",
                (task_id, claim_id, actor.worker_id),
            ).rowcount
            # A permit belongs to a specific claim, but a crash after claim release
            # must not allow another worker to reuse its token.
            conn.execute("DELETE FROM dp_dispatch_permits WHERE claim_id=?", (claim_id,))
            if changed:
                action = self.action_by_task(task_id)
                self._audit(
                    conn,
                    action,
                    "worker_claim_released",
                    {
                        "actor_type": "service",
                        "actor_id": actor.worker_id,
                        "claim_id": claim_id,
                    },
                )

    def _validate(self, conn, action, guard, native, repository):
        context = native.get("context") or {}
        resolution = native.get("resolution_data") or {}
        binding = self.current_run(action["task_id"], conn)
        operation = self.operation(action["operation_id"], conn)
        if (
            action["native_init_state"] != "paused"
            or content_hash(action["payload"]) != action["content_hash"]
            or action["payload"]["repository"] != repository
            or guard["action_version"] != action["version"]
            or guard["action_hash"] != action["content_hash"]
            or guard["requester_id"] != action["user_id"]
            or operation["action_id"] != action["action_id"]
            or operation["action_version"] != action["version"]
            or operation["action_hash"] != action["content_hash"]
            or native["status"] != "approved"
            or native["resolved_by"] != guard["approver_id"]
            or native["run_id"] != binding["native_run_id"]
            or native["session_id"] != binding["native_session_id"]
            or context.get("action_id") != action["action_id"]
            or context.get("action_hash") != action["content_hash"]
            or context.get("action_version") != action["version"]
            or context.get("project_id") != action["project_id"]
            or resolution.get("action_hash") != action["content_hash"]
            or resolution.get("action_version") != action["version"]
            or action["user_id"] == guard["approver_id"]
        ):
            raise ConflictError("Approval snapshot or native binding changed")
        if guard["expires_at"] <= self.clock():
            raise ConflictError("Approval expired")
        if guard["authorization_version"] != self.auth.authorization_version(
            action["project_id"], conn=conn
        ):
            raise ConflictError("Project authorization changed after approval")
        try:
            self.policy.authorize(
                Principal(action["user_id"], context["requester_credential_id"]),
                action["project_id"],
                "actions.propose",
                owner_id=action["user_id"],
                conn=conn,
            )
            self.policy.authorize(
                Principal(guard["approver_id"], resolution["approver_credential_id"]),
                action["project_id"],
                "approvals.decide",
                owner_id=action["user_id"],
                conn=conn,
            )
        except (AuthenticationError, AuthorizationError, KeyError) as exc:
            raise ConflictError("Requester or approver is no longer authorized") from exc

    def issue_permit(self, actor: ServiceActor, action_id, claim_id, repository, ttl_seconds=30):
        if not isinstance(actor, ServiceActor) or ttl_seconds <= 0:
            raise ValueError("Invalid dispatch actor or TTL")
        token = secrets.token_urlsafe(48)
        with self.connect(immediate=True) as conn:
            action = self.get_action(action_id, conn)
            claim = conn.execute(
                "SELECT * FROM dp_worker_claims WHERE task_id=?", (action["task_id"],)
            ).fetchone()
            if (
                not claim
                or not self._claim_matches_run(claim, action, conn)
                or (claim["worker_id"], claim["claim_id"]) != (actor.worker_id, claim_id)
                or claim["lease_expires_at"] <= self.clock()
            ):
                raise ConflictError("Worker claim missing or expired")
            guard = self.get_guard(action["approval_id"], conn)
            native = self.get_approval(action["approval_id"], conn)
            operation = self.operation(action["operation_id"], conn)
            if guard["state"] != "ready" or operation["state"] != "prepared":
                raise ConflictError("Action is not dispatchable")
            control = conn.execute(
                "SELECT cancel_requested FROM dp_task_control WHERE task_id=?", (action["task_id"],)
            ).fetchone()
            if control and control[0]:
                raise ConflictError("Cancellation requested")
            self._validate(conn, action, guard, native, repository)
            self._audit(
                conn,
                action,
                "authorization_checked",
                {
                    "actor_type": "service",
                    "actor_id": actor.worker_id,
                    "requester_id": action["user_id"],
                    "approver_id": guard["approver_id"],
                    "authorization_version": guard["authorization_version"],
                    "claim_id": claim_id,
                },
            )
            conn.execute(
                "INSERT INTO dp_dispatch_permits VALUES (?,?,?,?) ON CONFLICT(operation_id) "
                "DO UPDATE SET claim_id=excluded.claim_id,token_digest=excluded.token_digest,"
                "expires_at=excluded.expires_at",
                (
                    action["operation_id"],
                    claim_id,
                    hashlib.sha256(token.encode()).hexdigest(),
                    min(self.clock() + ttl_seconds, claim["lease_expires_at"], guard["expires_at"]),
                ),
            )
        return token

    def consume(self, action_id, token, repository):
        if not isinstance(token, str) or not 32 <= len(token) <= 256:
            raise ConflictError("Invalid dispatch permit")
        with self.connect(immediate=True) as conn:
            action = self.get_action(action_id, conn)
            operation = self.operation(action["operation_id"], conn)
            if operation["state"] != "prepared":
                raise ConflictError("Operation already dispatched")
            permit = conn.execute(
                "SELECT * FROM dp_dispatch_permits WHERE operation_id=?", (action["operation_id"],)
            ).fetchone()
            claim = conn.execute(
                "SELECT * FROM dp_worker_claims WHERE task_id=?", (action["task_id"],)
            ).fetchone()
            if (
                not permit
                or not claim
                or not self._claim_matches_run(claim, action, conn)
                or permit["claim_id"] != claim["claim_id"]
                or claim["lease_expires_at"] <= self.clock()
                or permit["expires_at"] <= self.clock()
                or not secrets.compare_digest(
                    permit["token_digest"], hashlib.sha256(token.encode()).hexdigest()
                )
            ):
                raise ConflictError("Dispatch permit is not current")
            control = conn.execute(
                "SELECT cancel_requested FROM dp_task_control WHERE task_id=?", (action["task_id"],)
            ).fetchone()
            if control and control[0]:
                raise ConflictError("Cancellation requested")
            guard = self.get_guard(action["approval_id"], conn)
            if guard["state"] != "ready":
                raise ConflictError("Approval is not ready")
            self._validate(
                conn, action, guard, self.get_approval(action["approval_id"], conn), repository
            )
            conn.execute(
                "UPDATE dp_action_guards SET state='consumed',version=version+1,updated_at=? "
                "WHERE approval_id=? AND state='ready'",
                (self.clock(), action["approval_id"]),
            )
            conn.execute(
                "UPDATE dp_operations SET state='dispatching',updated_at=? "
                "WHERE operation_id=? AND state='prepared'",
                (self.clock(), action["operation_id"]),
            )
            conn.execute(
                "DELETE FROM dp_dispatch_permits WHERE operation_id=?", (action["operation_id"],)
            )
            self._audit(
                conn,
                action,
                "operation_dispatching",
                {
                    "operation_id": action["operation_id"],
                    "action_hash": action["content_hash"],
                    "worker_id": claim["worker_id"],
                    "actor_type": "service",
                    "actor_id": claim["worker_id"],
                    "claim_id": claim["claim_id"],
                    "approver_id": guard["approver_id"],
                    "task_completed": False,
                },
            )
            return action

    def record_result(self, operation_id, state, *, number=None, url=None, error_code=None):
        if state not in {"succeeded", "failed", "unknown"}:
            raise ValueError("Invalid operation state")
        with self.connect(immediate=True) as conn:
            op = self.operation(operation_id, conn)
            if op["state"] == "succeeded":
                return op
            if op["state"] not in {"dispatching", "unknown"}:
                raise ConflictError("Operation has not dispatched")
            if state == "succeeded" and (
                type(number) is not int or number < 1 or not isinstance(url, str) or not url
            ):
                raise ValueError("Verified issue is required")
            conn.execute(
                "UPDATE dp_operations SET state=?,updated_at=? WHERE operation_id=?",
                (state, self.clock(), operation_id),
            )
            action = self.get_action(op["action_id"], conn)
            control = conn.execute(
                "SELECT cancel_requested FROM dp_task_control WHERE task_id=?", (action["task_id"],)
            ).fetchone()
            conn.execute(
                "INSERT INTO dp_operation_results VALUES (?,?,?,?,?,?) ON CONFLICT(operation_id) "
                "DO UPDATE SET issue_number=excluded.issue_number,issue_url=excluded.issue_url,"
                "verified_at=excluded.verified_at,error_code=excluded.error_code,"
                "late_cancel=excluded.late_cancel",
                (
                    operation_id,
                    number,
                    url,
                    self.clock() if state == "succeeded" else None,
                    error_code,
                    int(bool(control and control[0])),
                ),
            )
            self._audit(
                conn,
                action,
                "operation_" + state,
                {
                    "actor_type": "service",
                    "actor_id": "governed-writer",
                    "operation_state": state,
                    "issue_number": number,
                    "error_code": error_code,
                    "late_cancel": bool(control and control[0]),
                },
            )
            return self.operation(operation_id, conn)

    def request_cancel(self, principal: Principal, action_id):
        with self.connect(immediate=True) as conn:
            action = self.get_action(action_id, conn)
            self.policy.authorize(
                principal, action["project_id"], "tasks.cancel", action["user_id"], conn
            )
            op = self.operation(action["operation_id"], conn)
            if op["state"] == "succeeded":
                return "already_completed"
            if op["state"] in {"dispatching", "unknown"}:
                status = "action_in_flight"
            else:
                guard = self.get_guard(action["approval_id"], conn)
                if guard["state"] == "consumed":
                    status = "action_in_flight"
                else:
                    status = "cancelled"
                    conn.execute(
                        "UPDATE dp_action_guards SET state='revoked',version=version+1,updated_at=? "
                        "WHERE approval_id=? AND state IN ('pending','ready')",
                        (self.clock(), action["approval_id"]),
                    )
            conn.execute(
                "INSERT INTO dp_task_control VALUES (?,1,?,?) ON CONFLICT(task_id) DO UPDATE "
                "SET cancel_requested=1,requested_at=excluded.requested_at,"
                "requested_by=excluded.requested_by",
                (action["task_id"], self.clock(), principal.user_id),
            )
            self._audit(
                conn,
                action,
                "cancellation_requested",
                {
                    "actor_type": "user",
                    "actor_id": principal.user_id,
                    "cancel_result": status,
                },
            )
            return status

    def control(self, task_id):
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM dp_task_control WHERE task_id=?", (task_id,)
            ).fetchone()
            return dict(row) if row else None

    def invalidate_prepared(self, action_id, *, expired=False):
        with self.connect(immediate=True) as conn:
            action = self.get_action(action_id, conn)
            if self.operation(action["operation_id"], conn)["state"] != "prepared":
                raise ConflictError("Dispatched operation cannot be invalidated")
            conn.execute(
                "UPDATE dp_action_guards SET state=?,version=version+1,updated_at=? "
                "WHERE approval_id=? AND state IN ('pending','ready')",
                ("expired" if expired else "revoked", self.clock(), action["approval_id"]),
            )
            return self.get_guard(action["approval_id"], conn)

    def pending_actions(self):
        with self.connect() as conn:
            return [
                self._action(row)
                for row in conn.execute(
                    "SELECT a.* FROM dp_actions a JOIN dp_operations o ON o.action_id=a.action_id "
                    "JOIN dp_tasks t ON t.task_id=a.task_id "
                    "WHERE a.native_init_state='paused' "
                    "AND o.state IN ('prepared','dispatching','unknown','succeeded','failed') "
                    "AND t.status NOT IN ('COMPLETED','ERROR','CANCELLED','RECONCILIATION_REQUIRED') "
                    "ORDER BY a.created_at,a.action_id"
                )
            ]

    def terminal_paused_actions(self):
        with self.connect() as conn:
            return [
                self._action(row)
                for row in conn.execute(
                    "SELECT a.* FROM dp_actions a "
                    "JOIN dp_operations o ON o.action_id=a.action_id "
                    "JOIN dp_action_guards g ON g.approval_id=a.approval_id "
                    "JOIN dp_tasks t ON t.task_id=a.task_id "
                    "WHERE a.native_init_state='paused' AND o.state='prepared' "
                    "AND g.state IN ('rejected','revoked','expired') "
                    "AND t.status IN ('ERROR','CANCELLED') "
                    "ORDER BY a.created_at,a.action_id"
                )
            ]
