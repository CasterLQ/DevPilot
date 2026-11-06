from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from devpilot.auth.contracts import AuthenticationError, AuthorizationError
from devpilot.governance.approvals import ActionService, ApprovalService
from devpilot.governance.contracts import ConflictError, NotFoundError
from devpilot.governance.recovery import RecoveryService


class ProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_task_id: str = Field(min_length=1, max_length=128)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str
    expected_version: int = Field(strict=True, ge=1)


class RevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(strict=True, ge=1)


class ReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issue_number: int | None = Field(default=None, strict=True, ge=1)


def translate(operation):
    try:
        return operation()
    except (AuthenticationError, AuthorizationError) as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    except NotFoundError:
        raise HTTPException(404, "Action or approval not found") from None
    except ConflictError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError:
        raise HTTPException(400, "Invalid action or decision") from None


def governance_router(settings):
    router = APIRouter(prefix="/devpilot")
    actions, approvals, recovery = (
        ActionService(settings),
        ApprovalService(settings),
        RecoveryService(settings),
    )

    @router.post("/actions", status_code=202)
    def propose(
        body: ProposalRequest,
        request: Request,
        request_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=256),
    ):
        action = translate(
            lambda: actions.propose(request.state.principal, body.source_task_id, request_key)
        )
        return JSONResponse(
            action,
            status_code=202,
            headers={
                "Location": "/devpilot/tasks/"
                + action["task_id"]
                + "?"
                + urlencode({"project_id": action["project_id"]}),
                "X-Task-ID": action["task_id"],
            },
        )

    @router.get("/actions/{action_id}")
    def get_action(action_id: str, request: Request):
        return translate(lambda: actions.view(request.state.principal, action_id))

    @router.get("/approvals")
    def list_approvals(
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        execution_state: Literal["pending", "ready", "rejected", "expired", "revoked", "consumed"]
        | None = None,
    ):
        return translate(
            lambda: actions.approval_page(
                request.state.principal,
                project_id,
                limit=limit,
                offset=offset,
                execution_state=execution_state,
            )
        )

    @router.get("/approvals/{approval_id}")
    def get_approval(approval_id: str, request: Request):
        return translate(
            lambda: actions.view(
                request.state.principal, actions.store.get_guard(approval_id)["action_id"]
            )
        )

    @router.post("/approvals/{approval_id}/decision")
    def decide(approval_id: str, body: DecisionRequest, request: Request):
        return translate(
            lambda: approvals.decide(
                request.state.principal, approval_id, body.decision, body.expected_version
            )
        )

    @router.post("/approvals/{approval_id}/revoke")
    def revoke(approval_id: str, body: RevokeRequest, request: Request):
        return translate(
            lambda: approvals.revoke(request.state.principal, approval_id, body.expected_version)
        )

    @router.post("/tasks/{task_id}/resume")
    def resume(task_id: str, request: Request):
        return translate(lambda: recovery.resume(request.state.principal, task_id))

    @router.post("/tasks/{task_id}/reconcile")
    def reconcile(task_id: str, body: ReconcileRequest, request: Request):
        return translate(
            lambda: recovery.reconcile(request.state.principal, task_id, body.issue_number)
        )

    @router.post("/tasks/{task_id}/cancel")
    def cancel(task_id: str, request: Request):
        return translate(lambda: recovery.cancel(request.state.principal, task_id))

    return router
