"""Resume a persisted native pause under a durable worker claim."""

import asyncio
import json
import time
from uuid import uuid4

from devpilot.auth.contracts import AuthenticationError, AuthorizationError, Principal
from devpilot.governance.approvals import ApprovalService
from devpilot.governance.contracts import ConflictError, NotFoundError
from devpilot.governance.execution import ExecutionStore, ServiceActor
from devpilot.governance.workflow import build_publish_workflow
from devpilot.governance.writer_client import writer_call
from devpilot.observability import TaskTraceEvent, redact


class RecoveryService(ApprovalService):
    def __init__(self, settings, *, actor=None, writer=None, clock=time.time):
        super().__init__(settings, clock=clock)
        self.execution = ExecutionStore(settings.db_file, clock=clock)
        self.actor = actor or ServiceActor("local-worker-" + str(uuid4()))
        self.writer = writer or writer_call

    def _action(self, task_id):
        return self.execution.action_by_task(task_id)

    def _authorized(self, principal, action, permission):
        try:
            self.policy.authorize(
                principal, action["project_id"], permission, owner_id=action["user_id"]
            )
            if (
                permission in {"tasks.resume", "tasks.cancel"}
                and principal.user_id != action["user_id"]
            ):
                raise AuthorizationError(404)
        except (AuthenticationError, AuthorizationError):
            self._audit(
                action, "permission_denied", "user", principal.user_id, permission=permission
            )
            raise

    def _audit(self, action, event_type, actor_type, actor_id, **summary):
        with self.execution.connect(immediate=True) as conn:
            self.execution._audit(
                conn,
                action,
                event_type,
                {
                    "actor_type": actor_type,
                    "actor_id": actor_id,
                }
                | summary,
            )

    def _transition(self, action, status, outcome, event_type, reason=None):
        with self.execution.connect(immediate=True) as conn:
            row = conn.execute(
                "SELECT status,outcome FROM dp_tasks WHERE task_id=?", (action["task_id"],)
            ).fetchone()
            if row is None:
                raise NotFoundError("Task not found")
            if (row["status"], row["outcome"]) == (status, outcome):
                return
            if row["status"] in {"CANCELLED", "ERROR", "COMPLETED"} and outcome is None:
                return
            if row["status"] == "COMPLETED" and status != "COMPLETED":
                raise ConflictError("Completed task cannot regress")
            conn.execute(
                "UPDATE dp_tasks SET status=?,outcome=? WHERE task_id=?",
                (status, outcome, action["task_id"]),
            )
            binding = self.sink.current_run(action["task_id"], conn)
            event = TaskTraceEvent(
                **self.scope(action)
                .model_copy(update={"session_id": binding["native_session_id"]})
                .model_dump(),
                run_id=binding["native_run_id"],
                workflow_id=binding["workflow_id"],
                attempt_no=binding["attempt_no"],
                stage="Service",
                event_type=event_type,
                status=status.lower(),
                summary={
                    "action_id": action["action_id"],
                    "approval_id": action["approval_id"],
                    "action_hash": action["content_hash"],
                    "operation_id": action["operation_id"],
                    "reason_code": reason,
                    "task_completed": outcome == "completed",
                    "actor_type": "service",
                    "actor_id": "recovery-service",
                },
            )
            conn.execute(
                "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
                (
                    event.event_id,
                    action["task_id"],
                    json.dumps(redact(event.model_dump(), self.sink.secrets), ensure_ascii=False),
                ),
            )

    def _finish_from_operation(self, action):
        operation = self.execution.operation(action["operation_id"])
        if operation["state"] == "succeeded":
            self._transition(action, "COMPLETED", "completed", "task_completed")
        elif operation["state"] == "failed":
            self._transition(action, "ERROR", "failed", "task_failed", "github_rejected")
        elif operation["state"] in {"dispatching", "unknown"}:
            self._transition(
                action,
                "RECONCILIATION_REQUIRED",
                None,
                "task_reconciliation_required",
                "remote_result_unknown",
            )
        return self.execution.operation(action["operation_id"])

    def _writer_call(self, action, name, arguments):
        if self.writer is writer_call and not self.settings.github_write_token.get_secret_value():
            raise ConflictError("Dedicated GitHub write token is not configured")
        return asyncio.run(
            self.writer(self.settings, action["payload"]["repository"], name, arguments)
        )

    def _reconcile(self, action, issue_number=None):
        operation = self.execution.operation(action["operation_id"])
        if operation["state"] not in {"dispatching", "unknown"}:
            return operation
        try:
            result = self._writer_call(
                action,
                "reconcile_github_issue",
                {"action_id": action["action_id"], "issue_number": issue_number},
            )
        except (RuntimeError, TimeoutError, OSError):
            return self.execution.record_result(
                action["operation_id"], "unknown", error_code="writer_unavailable"
            )
        if result["state"] not in {"succeeded", "unknown"}:
            raise ConflictError("Writer reconciliation returned invalid state")
        return self.execution.operation(action["operation_id"])

    def reconcile(self, principal: Principal, task_id, issue_number=None):
        action = self._action(task_id)
        self._authorized(principal, action, "tasks.reconcile")
        if self.execution.operation(action["operation_id"])["state"] == "prepared":
            raise ConflictError("Operation was never dispatched")
        self._audit(
            action, "reconciliation_requested", "user", principal.user_id, issue_number=issue_number
        )
        operation = self._reconcile(action, issue_number)
        self._audit(
            action,
            "reconciliation_finished",
            "service",
            "governed-writer",
            operation_state=operation["state"],
        )
        self._finish_from_operation(action)
        if principal.user_id != action["user_id"]:
            return self.view(principal, action["action_id"])
        return self._view(action)

    def _view(self, action):
        return self.sink.result(self.scope(action))

    def resume(self, principal: Principal, task_id):
        action = self._action(task_id)
        self._authorized(principal, action, "tasks.resume")
        self._audit(action, "resume_requested", "user", principal.user_id)
        return self.advance(self.actor, task_id)

    def advance(self, actor: ServiceActor, task_id):
        if not isinstance(actor, ServiceActor):
            raise AuthorizationError()
        action = self._action(task_id)
        claim_id = self.execution.claim(actor, task_id)
        if claim_id is None:
            raise ConflictError("Another worker owns the task")
        try:
            self._audit(action, "recovery_started", "service", actor.worker_id, claim_id=claim_id)
            self._advance_claimed(actor, action, claim_id)
        finally:
            self.execution.release(actor, task_id, claim_id)
        return self._view(action)

    def _advance_claimed(self, actor, action, claim_id):
        control = self.execution.control(action["task_id"])
        operation = self.execution.operation(action["operation_id"])
        if control and control["cancel_requested"] and operation["state"] == "prepared":
            self._transition(
                action, "CANCELLED", "cancelled", "task_cancelled", "cancelled_before_dispatch"
            )
            self._stop_native(action)
            return self._view(action)
        if operation["state"] in {"dispatching", "unknown"}:
            self._audit(
                action, "reconciliation_started", "service", actor.worker_id, claim_id=claim_id
            )
            self._reconcile(action)
            operation = self.execution.operation(action["operation_id"])
            self._audit(
                action,
                "reconciliation_finished",
                "service",
                actor.worker_id,
                claim_id=claim_id,
                operation_state=operation["state"],
            )
            if operation["state"] != "succeeded":
                self._finish_from_operation(action)
                return self._view(action)
        if operation["state"] == "failed":
            self._finish_from_operation(action)
            return self._view(action)
        guard = self.execution.get_guard(action["approval_id"])
        if operation["state"] == "prepared" and guard["state"] in {
            "rejected",
            "revoked",
            "expired",
        }:
            self._transition(action, "ERROR", "failed", "task_failed", "approval_" + guard["state"])
            self._stop_native(action)
            return self._view(action)
        if operation["state"] == "prepared" and self._expire(action):
            self._stop_native(action)
            return self._view(action)
        if operation["state"] == "prepared" and guard["state"] == "pending":
            native = self.execution.get_approval(action["approval_id"])
            if native["status"] in {"approved", "rejected"}:
                try:
                    if native["status"] == "rejected":
                        self._reject_guard(action)
                    else:
                        self._activate_guard(
                            action,
                            Principal(
                                native["resolved_by"],
                                (native.get("resolution_data") or {}).get(
                                    "approver_credential_id", ""
                                ),
                            ),
                        )
                except (AuthenticationError, AuthorizationError, ConflictError):
                    self.execution.invalidate_prepared(action["action_id"])
                    self._transition(
                        action, "ERROR", "failed", "task_failed", "approval_repair_invalid"
                    )
                    self._stop_native(action)
                    return self._view(action)
                guard = self.execution.get_guard(action["approval_id"])
            else:
                try:
                    self._requester_allowed(action, native)
                except ConflictError:
                    self.execution.invalidate_prepared(action["action_id"])
                    self._transition(
                        action, "ERROR", "failed", "task_failed", "requester_not_authorized"
                    )
                    self._stop_native(action)
                    return self._view(action)
        if operation["state"] == "prepared" and guard["state"] != "ready":
            if guard["state"] in {"rejected", "revoked", "expired"}:
                self._stop_native(action)
                return self._view(action)
            raise ConflictError("Task is waiting for approval")
        if operation["state"] == "prepared":
            native = self.execution.get_approval(action["approval_id"])
            try:
                with self.execution.connect() as conn:
                    self.execution._validate(
                        conn, action, guard, native, action["payload"]["repository"]
                    )
            except ConflictError as exc:
                reason = (
                    "approval_expired"
                    if "expired" in str(exc).lower()
                    else "authorization_or_snapshot_invalid"
                )
                self.execution.invalidate_prepared(
                    action["action_id"], expired=reason == "approval_expired"
                )
                self._transition(action, "ERROR", "failed", "task_failed", reason)
                self._stop_native(action)
                return self._view(action)
        if operation["state"] == "prepared" and self.writer is writer_call:
            if not self.settings.github_write_token.get_secret_value():
                raise ConflictError("Dedicated GitHub write token is not configured")
        if operation["state"] == "prepared":
            self._transition(action, "RECOVERING", None, "task_recovering")
        workflow = build_publish_workflow(
            self.settings,
            action["action_id"],
            dispatch=lambda _: self._dispatch(actor, action, claim_id),
        )
        binding = self.execution.current_run(task_id=action["task_id"])
        paused = workflow.get_run_output(
            run_id=binding["native_run_id"],
            session_id=binding["native_session_id"],
            user_id=action["user_id"],
        )
        if paused and paused.is_paused:
            paused.step_requirements[-1].confirm()
            workflow.continue_run(
                run_id=binding["native_run_id"],
                session_id=binding["native_session_id"],
                step_requirements=paused.step_requirements,
            )
        if self.execution.operation(action["operation_id"])["state"] == "prepared":
            control = self.execution.control(action["task_id"])
            cancelled = bool(control and control["cancel_requested"])
            self.execution.invalidate_prepared(action["action_id"])
            self._transition(
                action,
                "CANCELLED" if cancelled else "ERROR",
                "cancelled" if cancelled else "failed",
                "task_cancelled" if cancelled else "task_failed",
                "cancelled_before_dispatch" if cancelled else "native_did_not_dispatch",
            )
            self._stop_native(action)
            return self._view(action)
        self._finish_from_operation(action)
        return self._view(action)

    def _dispatch(self, actor, action, claim_id):
        operation = self.execution.operation(action["operation_id"])
        if operation["state"] == "prepared":
            permit = self.execution.issue_permit(
                actor, action["action_id"], claim_id, action["payload"]["repository"]
            )
            self._writer_call(
                action,
                "dispatch_github_issue",
                {"action_id": action["action_id"], "permit": permit},
            )
        operation = self.execution.operation(action["operation_id"])
        if operation["state"] == "prepared":
            raise ConflictError("Writer did not consume permit")
        return {
            "kind": "github_issue",
            "operation_state": operation["state"],
            "issue_number": (operation["result"] or {}).get("issue_number"),
            "task_completed": operation["state"] == "succeeded",
        }

    def cancel(self, principal: Principal, task_id):
        action = self._action(task_id)
        self._authorized(principal, action, "tasks.cancel")
        state = self.execution.request_cancel(principal, action["action_id"])
        if state == "cancelled":
            self.sink.db.update_approval(action["approval_id"], status="revoked")
            claim = self.execution.claim(self.actor, task_id)
            if claim is not None:
                try:
                    self._stop_native(action)
                    self._transition(
                        action,
                        "CANCELLED",
                        "cancelled",
                        "task_cancelled",
                        "cancelled_before_dispatch",
                    )
                finally:
                    self.execution.release(self.actor, task_id, claim)
            else:
                state = "cancel_requested"
                binding = self.execution.current_run(task_id)
                build_publish_workflow(self.settings, action["action_id"]).cancel_run(
                    binding["native_run_id"]
                )
                self._transition(
                    action, "CANCEL_REQUESTED", None, "task_cancel_requested", "worker_stopping"
                )
        elif state == "action_in_flight":
            self._transition(
                action,
                "CANCEL_REQUESTED",
                None,
                "task_cancel_requested",
                "action_in_flight",
            )
        return {"cancel_result": state, "task": self._view(action)}

    def _stop_native(self, action):
        binding = self.execution.current_run(action["task_id"])
        workflow = build_publish_workflow(self.settings, action["action_id"])
        paused = workflow.get_run_output(
            run_id=binding["native_run_id"],
            session_id=binding["native_session_id"],
            user_id=action["user_id"],
        )
        if paused and paused.is_paused:
            paused.step_requirements[-1].reject()
            workflow.continue_run(
                run_id=binding["native_run_id"],
                session_id=binding["native_session_id"],
                step_requirements=paused.step_requirements,
            )
            return True
        return False

    def recover_pending(self, actor: ServiceActor):
        if not isinstance(actor, ServiceActor):
            raise AuthorizationError()
        results = []
        for action in self.execution.pending_actions():
            try:
                results.append(self.advance(actor, action["task_id"]))
            except (ConflictError, NotFoundError):
                continue
        for action in self.execution.terminal_paused_actions():
            try:
                if self._native_paused(action):
                    results.append(self.advance(actor, action["task_id"]))
            except (ConflictError, NotFoundError):
                continue
        return results

    def _native_paused(self, action):
        binding = self.execution.current_run(action["task_id"])
        workflow = build_publish_workflow(self.settings, action["action_id"])
        output = workflow.get_run_output(
            run_id=binding["native_run_id"],
            session_id=binding["native_session_id"],
            user_id=action["user_id"],
        )
        return bool(output and output.is_paused)
