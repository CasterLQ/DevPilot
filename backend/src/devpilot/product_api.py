"""Authenticated product history endpoints for the existing BFF."""

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from devpilot.observability import TraceSink
from devpilot.product_queries import ProductQueries

TaskLifecycle = Literal[
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    "paused",
    "waiting_approval",
    "recovering",
    "cancel_requested",
    "reconciliation_required",
]


class TaskSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    run_id: str
    session_id: str
    project_id: str
    workflow_id: str
    status: str
    lifecycle: str
    started_at: float
    summary: str


class SessionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    project_id: str
    title: str
    updated_at: float
    task_count: int
    last_task_id: str


class TaskPage(BaseModel):
    items: list[TaskSummary]
    total: int
    limit: int
    offset: int


class SessionPage(BaseModel):
    items: list[SessionSummary]
    total: int
    limit: int
    offset: int


class SessionTurn(BaseModel):
    task: dict[str, Any]
    user_message: str | None


class SessionDetail(BaseModel):
    session_id: str
    project_id: str
    items: list[SessionTurn]
    total: int
    limit: int
    offset: int


def product_router(settings):
    router = APIRouter(prefix="/devpilot", tags=["Product history"])
    sink = TraceSink(
        settings.db_file,
        secrets=(
            settings.model_api_key.get_secret_value(),
            settings.github_token.get_secret_value(),
            settings.github_write_token.get_secret_value(),
        ),
    )
    queries = ProductQueries(settings, sink)

    @router.get("/tasks", response_model=TaskPage)
    def tasks(
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        q: str | None = Query(None, max_length=200),
        lifecycle: TaskLifecycle | None = None,
        workflow_id: str | None = Query(None, min_length=1, max_length=128),
        started_from: float | None = Query(None, ge=0, allow_inf_nan=False),
        started_before: float | None = Query(None, ge=0, allow_inf_nan=False),
    ):
        if (
            started_from is not None
            and started_before is not None
            and started_from >= started_before
        ):
            raise HTTPException(422, "started_from must be less than started_before")
        return queries.tasks(
            request.state.principal,
            project_id,
            limit=limit,
            offset=offset,
            q=q,
            lifecycle=lifecycle,
            workflow_id=workflow_id,
            started_from=started_from,
            started_before=started_before,
        )

    @router.get("/sessions", response_model=SessionPage)
    def sessions(
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        q: str | None = Query(None, max_length=200),
    ):
        return queries.sessions(
            request.state.principal, project_id, limit=limit, offset=offset, q=q
        )

    @router.get("/sessions/{session_id}", response_model=SessionDetail)
    def session(
        session_id: str,
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        return queries.session(
            request.state.principal, project_id, session_id, limit=limit, offset=offset
        )

    return router
