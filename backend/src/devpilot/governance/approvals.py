"""Scoped action proposals and native approval / application guard coordination."""

import json
import time
from uuid import uuid4

from devpilot.auth.contracts import AuthenticationError, AuthorizationError, Principal
from devpilot.auth.policy import Policy
from devpilot.auth.service import AuthService
from devpilot.contracts import TaskScope
from devpilot.governance.contracts import ConflictError, GovernedTaskResult, NotFoundError
from devpilot.governance.store import GovernanceStore, content_hash
from devpilot.governance.workflow import build_publish_workflow
from devpilot.memory.policies import reject_sensitive
from devpilot.observability import TaskTraceEvent, TraceSink, redact
from devpilot.projects import ProjectRegistry


class ActionService:
    def __init__(self, settings, clock=time.time):
        self.settings, self.clock = settings, clock
        self.sink = TraceSink(
            settings.db_file,
            secrets=(
                settings.model_api_key.get_secret_value(),
                settings.github_token.get_secret_value(),
                settings.github_write_token.get_secret_value(),
            ),
        )
        self.store = GovernanceStore(settings.db_file, clock=clock)
        self.auth = AuthService(settings.db_file, clock=clock)
        self.policy = Policy(self.auth)

    @staticmethod
    def scope(action):
        return TaskScope(
            user_id=action["user_id"],
            project_id=action["project_id"],
            session_id=action["session_id"],
            task_id=action["task_id"],
        )

    def _source(self, principal, source_task_id):
        self.auth.validate_principal(principal)
        with self.store.connect() as conn:
            row = conn.execute(
                "SELECT project_id FROM dp_tasks WHERE task_id=? AND user_id=?",
                (source_task_id, principal.user_id),
            ).fetchone()
        if row is None:
            raise NotFoundError("Source task not found")
        project_id = row[0]
        self.policy.authorize(principal, project_id, "actions.propose", owner_id=principal.user_id)
        scope = self.sink.lookup(principal.user_id, project_id, source_task_id)
        view = self.sink.result(scope)
        report = view.get("content") or {}
        if (
            view["status"] != "COMPLETED"
            or not view["task_completed"]
            or report.get("outcome") != "completed"
        ):
            raise ConflictError("A completed analysis is required")
        if view["workflow_id"] != "devpilot-analysis":
            raise ConflictError("Source must be an analysis")
        project = ProjectRegistry(self.settings).get(project_id)
        if (
            not project.github_repository
            or report.get("repository") != project.github_repository
            or report.get("repository_mode") != "github"
        ):
            raise ConflictError("Analysis and configured target repository must match")
        issues = report.get("issues") or []
        if not issues:
            raise ConflictError("No supported issue evidence")
        issue = issues[0]
        allowed = set(report.get("evidence_catalog", {}))
        for item in report.get("documents", []) + report.get("commits", []):
            allowed.update(str(item[k]) for k in ("source", "evidence_id", "url") if item.get(k))
        for event in view["events"]:
            if event["event_type"] == "tool_completed":
                allowed.update(event.get("source_refs", []))
        refs = issue.get("evidence", [])
        if not refs or not set(refs) <= allowed:
            raise ConflictError("Unsupported evidence reference")
        title = issue["title"]
        body = issue["recommendation"] + "\n\nEvidence:\n" + "\n".join("- " + ref for ref in refs)
        reject_sensitive(title + "\n" + body)
        raw = title + body
        if any(secret and secret in raw for secret in self.sink.secrets):
            raise ValueError("Sensitive action content")
        payload = {
            "repository": project.github_repository,
            "title": title,
            "body": body,
            "evidence": refs,
            "risk": "Creates one public or private repository Issue and may notify subscribers; no code is changed.",
        }
        return (
            project_id,
            view,
            {
                "task_id": source_task_id,
                "run_id": view["run_id"],
                "report_hash": content_hash(report),
            },
            payload,
        )

    def _event(self, conn, action, status, event_type, summary):
        binding = self.sink.current_run(action["task_id"], conn)
        conn.execute(
            "UPDATE dp_tasks SET status=?,outcome=? WHERE task_id=?",
            (status, "failed" if status == "ERROR" else None, action["task_id"]),
        )
        event = TaskTraceEvent(
            **self.scope(action)
            .model_copy(update={"session_id": binding["native_session_id"]})
            .model_dump(),
            run_id=binding["native_run_id"],
            workflow_id=binding["workflow_id"],
            attempt_no=binding["attempt_no"],
            stage="Approval",
            event_type=event_type,
            status=status.lower(),
            summary={
                "action_id": action["action_id"],
                "approval_id": action["approval_id"],
                "operation_id": action["operation_id"],
                "action_hash": action["content_hash"],
                "actor_type": "service",
                "actor_id": "approval-service",
            }
            | summary,
        )
        conn.execute(
            "INSERT INTO dp_trace_events(event_id,task_id,event) VALUES (?,?,?)",
            (
                event.event_id,
                action["task_id"],
                json.dumps(redact(event.model_dump(), self.sink.secrets), ensure_ascii=False),
            ),
        )

    def propose(self, principal, source_task_id, request_key):
        project_id, source_view, source, payload = self._source(principal, source_task_id)
        scope = TaskScope(
            user_id=principal.user_id,
            project_id=project_id,
            session_id="gov-" + str(uuid4()),
            task_id=str(uuid4()),
        )
        action = self.store.create_action(scope, source, payload, request_key, self.clock() + 86400)
        if self.store.claim_initialization(action["action_id"]):
            scope = self.scope(action)
            run_id = str(uuid4())
            try:
                self.policy.authorize(
                    principal, project_id, "actions.propose", owner_id=principal.user_id
                )
                self.sink.bind(scope, workflow_id="devpilot-publish-issue", native_run_id=run_id)
                workflow = build_publish_workflow(self.settings, action["action_id"])
                paused = workflow.run(
                    "Prepare the frozen action for human review",
                    user_id=principal.user_id,
                    session_id=scope.session_id,
                    run_id=run_id,
                )
                if not paused.is_paused:
                    raise ConflictError("Expected a persisted human approval pause")
                self.sink.pause(scope)
                self.sink.db.create_approval(
                    {
                        "id": action["approval_id"],
                        "run_id": run_id,
                        "session_id": scope.session_id,
                        "status": "pending",
                        "source_type": "workflow",
                        "pause_type": "step",
                        "approval_type": "required",
                        "workflow_id": "devpilot-publish-issue",
                        "user_id": principal.user_id,
                        "expires_at": int(action["expires_at"]),
                        "requirements": [r.to_dict() for r in paused.step_requirements],
                        "context": {
                            "action_id": action["action_id"],
                            "action_hash": action["content_hash"],
                            "action_version": action["version"],
                            "project_id": project_id,
                            "requester_credential_id": principal.credential_id,
                        },
                        "run_status": "PAUSED",
                    }
                )
                self.store.set_initialization_state(action["action_id"], "paused")
                self.sink.emit(
                    scope,
                    "Approval",
                    "action_proposed",
                    status="waiting_approval",
                    summary={
                        "actor_type": "user",
                        "actor_id": principal.user_id,
                        "action_id": action["action_id"],
                        "approval_id": action["approval_id"],
                        "operation_id": action["operation_id"],
                        "action_hash": action["content_hash"],
                        "task_completed": False,
                    },
                )
            except Exception:
                with self.store.connect(immediate=True) as conn:
                    self.store.set_initialization_state(action["action_id"], "failed", conn=conn)
                    conn.execute(
                        "UPDATE dp_action_guards SET state='revoked',version=version+1,updated_at=? WHERE approval_id=? AND state='pending'",
                        (self.clock(), action["approval_id"]),
                    )
                    if self.sink.current_run(action["task_id"], conn):
                        self._event(
                            conn,
                            action,
                            "ERROR",
                            "task_failed",
                            {"reason_code": "initialization_failed", "task_completed": False},
                        )
                raise
        return self.view(principal, action["action_id"])

    def _approval_visibility(self, principal, project_id, conn):
        self.policy.authorize(principal, project_id, "approvals.read", conn=conn)
        return bool(
            conn.execute(
                "SELECT 1 FROM dp_auth_roles WHERE user_id=? AND project_id=? AND role='approver'",
                (principal.user_id, project_id),
            ).fetchone()
        )

    def approval_page(self, principal, project_id, *, limit=20, offset=0, execution_state=None):
        try:
            ProjectRegistry(self.settings).get(project_id)
        except ValueError:
            raise NotFoundError("Project not found") from None
        with self.store.connect() as conn:
            all_owners = self._approval_visibility(principal, project_id, conn)
            params = {
                "project_id": project_id,
                "user_id": principal.user_id,
                "all_owners": all_owners,
                "execution_state": execution_state,
                "limit": limit,
                "offset": offset,
            }
            selection = """FROM dp_actions a JOIN dp_action_guards g ON g.action_id=a.action_id
                WHERE a.project_id=:project_id
                AND (:all_owners=1 OR a.user_id=:user_id)
                AND (:execution_state IS NULL OR g.state=:execution_state)
            """
            total = conn.execute("SELECT COUNT(*) " + selection, params).fetchone()[0]
            rows = conn.execute(
                "SELECT a.action_id "
                + selection
                + " ORDER BY a.created_at DESC,a.action_id DESC LIMIT :limit OFFSET :offset",
                params,
            ).fetchall()
        items = [self.view(principal, row["action_id"]) for row in rows]
        if execution_state is not None and any(
            item["execution_state"] != execution_state for item in items
        ):
            raise ConflictError("Approval state changed; reload approvals")
        with self.store.connect() as conn:
            if self._approval_visibility(principal, project_id, conn) != all_owners:
                raise ConflictError("Approval visibility changed; reload approvals")
        return {"approvals": items, "total": total, "limit": limit, "offset": offset}

    def view(self, principal, action_id):
        action = self.store.get_action(action_id)
        self.policy.authorize(
            principal, action["project_id"], "actions.read", owner_id=action["user_id"]
        )
        guard = self.store.get_guard(action["approval_id"])
        from devpilot.governance.execution import ExecutionStore

        operation = ExecutionStore(self.settings.db_file).operation(action["operation_id"])
        try:
            native = self.store.get_approval(action["approval_id"])
        except NotFoundError:
            native = {"status": action["native_init_state"], "resolved_by": None}
        try:
            binding = self.store.current_run(action["task_id"])
        except NotFoundError:
            if action["native_init_state"] == "paused":
                raise ConflictError("Initialized action has no run binding") from None
            binding = None
        status = {"ready": "approved", "pending": native["status"]}.get(
            guard["state"], guard["state"]
        )
        reason = (
            "initialization_failed"
            if action["native_init_state"] == "failed"
            else "approval_" + guard["state"]
            if guard["state"] in {"rejected", "revoked", "expired"}
            else None
        )
        task = self.sink.lookup(action["user_id"], action["project_id"], action["task_id"])
        business = self.sink.result(task) if task and binding else None
        outcome = business["outcome"] if business else ("failed" if reason else None)
        if business:
            reason = business["reason_code"]
        result = GovernedTaskResult(
            native_status=business["native_status"] if business else None,
            outcome=outcome,
            task_completed=business["task_completed"] if business else False,
            reason_code=reason,
            operation_state=business["operation_state"] if business else operation["state"],
            issue_number=business["issue_number"] if business else None,
            issue_url=business["issue_url"] if business else None,
            late_cancel=business["late_cancel"] if business else False,
        )
        return (
            {
                key: action[key]
                for key in (
                    "action_id",
                    "task_id",
                    "user_id",
                    "project_id",
                    "version",
                    "operation_id",
                    "approval_id",
                    "source_task_id",
                    "source_run_id",
                    "payload",
                    "content_hash",
                    "expires_at",
                    "native_init_state",
                )
                if principal.user_id == action["user_id"]
                or key not in {"source_task_id", "source_run_id"}
            }
            | {
                "action_version": action["version"],
                "version": guard["version"],
                "approval_status": status,
                "execution_state": guard["state"],
                "approver_id": guard["approver_id"],
                "status": business["status"] if business else "ERROR" if reason else "PENDING",
                "lifecycle": business["lifecycle"]
                if business
                else "failed"
                if reason
                else "pending",
                "is_terminal": business["is_terminal"]
                if business
                else action["native_init_state"] == "failed",
            }
            | result.model_dump()
        )


class ApprovalService(ActionService):
    def _check_snapshot(self, action, guard, native):
        if action["native_init_state"] != "paused":
            raise ConflictError("Action initialization is incomplete")
        context = native.get("context") or {}
        if (
            content_hash(action["payload"]) != action["content_hash"]
            or guard["action_hash"] != action["content_hash"]
            or guard["action_version"] != action["version"]
            or context.get("action_hash") != action["content_hash"]
            or context.get("action_id") != action["action_id"]
            or context.get("project_id") != action["project_id"]
            or context.get("action_version") != action["version"]
        ):
            raise ConflictError("Action snapshot integrity check failed")
        binding = self.store.current_run(action["task_id"])
        if (
            not binding
            or native["run_id"] != binding["native_run_id"]
            or native["session_id"] != binding["native_session_id"]
        ):
            raise ConflictError("Approval run binding mismatch")

    def _requester_allowed(self, action, native, conn=None):
        requester = Principal(action["user_id"], native["context"]["requester_credential_id"])
        try:
            self.policy.authorize(
                requester,
                action["project_id"],
                "actions.propose",
                owner_id=action["user_id"],
                conn=conn,
            )
        except (AuthenticationError, AuthorizationError) as exc:
            raise ConflictError("Requester is no longer authorized") from exc

    def _expire(self, action):
        expired = False
        with self.store.connect(immediate=True) as conn:
            guard = self.store.get_guard(action["approval_id"], conn=conn)
            if guard["expires_at"] <= self.clock() and guard["state"] in {"pending", "ready"}:
                conn.execute(
                    "UPDATE dp_action_guards SET state='expired',version=version+1,updated_at=? WHERE approval_id=?",
                    (self.clock(), action["approval_id"]),
                )
                self._event(
                    conn,
                    action,
                    "ERROR",
                    "task_failed",
                    {"reason_code": "approval_expired", "task_completed": False},
                )
                expired = True
        if expired:
            self.sink.db.update_approval(action["approval_id"], status="expired")
        return expired or self.store.get_guard(action["approval_id"])["state"] == "expired"

    def _activate_guard(self, action, principal):
        native = self.store.get_approval(action["approval_id"])
        with self.store.connect(immediate=True) as conn:
            current = self.store.get_action(action["action_id"], conn=conn)
            guard = self.store.get_guard(action["approval_id"], conn=conn)
            self._check_snapshot(current, guard, native)
            self.policy.authorize(
                principal,
                action["project_id"],
                "approvals.decide",
                owner_id=action["user_id"],
                conn=conn,
            )
            self._requester_allowed(current, native, conn)
            if principal.user_id == action["user_id"]:
                raise AuthorizationError()
            if guard["expires_at"] <= self.clock():
                raise ConflictError("Approval expired")
            if native["status"] != "approved" or native.get("resolved_by") != principal.user_id:
                raise ConflictError("Native approval is not valid")
            if guard["state"] == "pending":
                conn.execute(
                    "UPDATE dp_action_guards SET state='ready',approver_id=?,authorization_version=?,version=version+1,updated_at=? WHERE approval_id=? AND state='pending'",
                    (
                        principal.user_id,
                        self.auth.authorization_version(action["project_id"], conn=conn),
                        self.clock(),
                        action["approval_id"],
                    ),
                )
                self._event(
                    conn,
                    action,
                    "PENDING",
                    "approval_approved",
                    {
                        "approver_id": principal.user_id,
                        "actor_type": "user",
                        "actor_id": principal.user_id,
                        "action_hash": action["content_hash"],
                        "task_completed": False,
                    },
                )
            elif guard["state"] != "ready":
                raise ConflictError("Approval cannot become ready")

    def decide(self, principal, approval_id, decision, expected_version):
        if decision not in {"approve", "reject"}:
            raise ValueError("Unknown decision")
        guard = self.store.get_guard(approval_id)
        action = self.store.get_action(guard["action_id"])
        self.policy.authorize(
            principal, action["project_id"], "approvals.decide", owner_id=action["user_id"]
        )
        if principal.user_id == action["user_id"]:
            raise AuthorizationError()
        if self._expire(action):
            raise ConflictError("Approval expired")
        native = self.store.get_approval(approval_id)
        self._check_snapshot(action, guard, native)
        self._requester_allowed(action, native)
        desired = "approved" if decision == "approve" else "rejected"
        if guard["state"] not in {"pending", "ready", "rejected"}:
            raise ConflictError("Approval is terminal")
        if native["status"] == "pending":
            if guard["version"] != expected_version:
                raise ConflictError("Approval version conflict")
            result = self.sink.db.update_approval(
                approval_id,
                expected_status="pending",
                status=desired,
                resolved_by=principal.user_id,
                resolved_at=int(self.clock()),
                resolution_data={
                    "decision": decision,
                    "action_hash": action["content_hash"],
                    "action_version": action["version"],
                    "approver_credential_id": principal.credential_id,
                },
            )
            native = result or self.store.get_approval(approval_id)
        if native["status"] != desired or native.get("resolved_by") != principal.user_id:
            raise ConflictError("Approval already resolved")
        if decision == "approve":
            self._activate_guard(action, principal)
        else:
            self._reject_guard(action)
        return self.view(principal, action["action_id"])

    def _reject_guard(self, action):
        """Mirror a durable rejection without granting any execution authority."""
        with self.store.connect(immediate=True) as conn:
            native = self.store.get_approval(action["approval_id"], conn=conn)
            current = self.store.get_action(action["action_id"], conn=conn)
            guard = self.store.get_guard(action["approval_id"], conn=conn)
            self._check_snapshot(current, guard, native)
            if (
                native["status"] != "rejected"
                or not native.get("resolved_by")
                or native["resolved_by"] == action["user_id"]
            ):
                raise ConflictError("Native rejection is not valid")
            if guard["state"] == "pending":
                conn.execute(
                    "UPDATE dp_action_guards SET state='rejected',approver_id=?,version=version+1,updated_at=? WHERE approval_id=? AND state='pending'",
                    (native["resolved_by"], self.clock(), action["approval_id"]),
                )
                self._event(
                    conn,
                    action,
                    "ERROR",
                    "task_failed",
                    {
                        "reason_code": "approval_rejected",
                        "approver_id": native["resolved_by"],
                        "actor_type": "user",
                        "actor_id": native["resolved_by"],
                        "task_completed": False,
                    },
                )
            elif guard["state"] not in {"rejected", "revoked", "expired", "consumed"}:
                raise ConflictError("Approval cannot be rejected")

    def revoke(self, principal, approval_id, expected_version):
        guard = self.store.get_guard(approval_id)
        action = self.store.get_action(guard["action_id"])
        with self.store.connect(immediate=True) as conn:
            self.policy.authorize(
                principal,
                action["project_id"],
                "approvals.revoke",
                owner_id=action["user_id"],
                conn=conn,
            )
            guard = self.store.get_guard(approval_id, conn=conn)
            if guard["state"] == "revoked":
                return self.view(principal, action["action_id"])
            if guard["version"] != expected_version or guard["state"] not in {"pending", "ready"}:
                raise ConflictError("Approval cannot be revoked")
            conn.execute(
                "UPDATE dp_action_guards SET state='revoked',version=version+1,updated_at=? WHERE approval_id=?",
                (self.clock(), approval_id),
            )
            self._event(
                conn,
                action,
                "ERROR",
                "task_failed",
                {
                    "reason_code": "approval_revoked",
                    "actor_id": principal.user_id,
                    "actor_type": "user",
                    "task_completed": False,
                },
            )
        self.sink.db.update_approval(
            approval_id,
            status="revoked",
            resolved_by=principal.user_id,
            resolved_at=int(self.clock()),
        )
        return self.view(principal, action["action_id"])

    def repair(self, approval_id):
        guard = self.store.get_guard(approval_id)
        action = self.store.get_action(guard["action_id"])
        if guard["state"] in {"revoked", "expired", "rejected", "consumed"}:
            native = self.store.get_approval(approval_id)
            if guard["state"] != "consumed" and native["status"] != guard["state"]:
                self.sink.db.update_approval(approval_id, status=guard["state"])
            actor = Principal(action["user_id"], native["context"]["requester_credential_id"])
            return self.view(actor, action["action_id"])
        native = self.store.get_approval(approval_id)
        if native["status"] == "rejected":
            self._reject_guard(action)
            actor = Principal(action["user_id"], native["context"]["requester_credential_id"])
            return self.view(actor, action["action_id"])
        if native["status"] == "approved":
            credential = (native.get("resolution_data") or {}).get("approver_credential_id", "")
            actor = Principal(native["resolved_by"], credential)
            if self._expire(action):
                raise ConflictError("Approval expired")
            self._activate_guard(action, actor)
            return self.view(actor, action["action_id"])
        raise ConflictError("No recoverable native approval decision")
