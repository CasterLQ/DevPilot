"""Authenticated aggregate DTOs and read-only product routes."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from devpilot.product_api import TaskSummary


class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Window(DTO):
    started_from: float | None
    started_before: float | None


class Metadata(DTO):
    project_id: str
    generated_at: float
    time_basis: Literal["task_started_at"]
    window: Window


class TaskCounts(DTO):
    total: int
    by_lifecycle: dict[str, int]


class PendingApprovals(DTO):
    count: int
    state: Literal["pending"]
    scope: Literal["own", "project"]
    time_basis: Literal["current_all_time"]


class Dashboard(Metadata):
    task_counts: TaskCounts | None
    recent_tasks: list[TaskSummary] | None
    pending_approvals: PendingApprovals | None


class Coverage(DTO):
    task_count: int
    attempt_count: int


class TerminalCounts(DTO):
    unit: Literal["terminal_event"]
    total: int
    completed: int
    failed: int
    unclassified: int


class Attribution(DTO):
    recorded_mcp: int
    legacy_mcp: int
    other: int


class ToolCounts(TerminalCounts):
    attribution: Attribution


class Usage(DTO):
    reported_total_tokens: int | None
    sample_count: int
    eligible_count: int
    coverage_unit: Literal["role_terminal_event"]


class Duration(DTO):
    unit: Literal["ms"]
    measurement: str
    sum_ms: float | None
    mean_ms: float | None
    min_ms: float | None
    max_ms: float | None
    sample_count: int
    eligible_count: int


class Durations(DTO):
    role_execution: Duration
    tool_call: Duration
    task_wall_clock: Duration
    provider_request: None


class Metrics(DTO):
    coverage: Coverage
    terminal_tools: ToolCounts
    role_executions: TerminalCounts
    usage: Usage
    durations: Durations


class Bucket(Metrics):
    started_from: float
    started_before: float


class Trend(DTO):
    time_basis: Literal["task_started_at"]
    alignment: Literal["unix_epoch_utc"]
    bucket_seconds: int
    buckets: list[Bucket]


class ObservabilitySummary(Metadata, Metrics):
    workflow_id: str | None
    provider_request_count: None
    cost: None
    trend: Trend


def selected_window(
    started_from: float | None = Query(None, ge=0, allow_inf_nan=False),
    started_before: float | None = Query(None, ge=0, allow_inf_nan=False),
):
    if started_from is not None and started_before is not None and started_from >= started_before:
        raise HTTPException(422, "started_from must be less than started_before")
    return {"started_from": started_from, "started_before": started_before}


def insights_router(queries):
    router = APIRouter(prefix="/devpilot", tags=["Product insights"])

    @router.get("/dashboard", response_model=Dashboard)
    def dashboard(
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        window: dict = Depends(selected_window),
    ):
        return queries.dashboard(request.state.principal, project_id, **window)

    @router.get("/observability/summary", response_model=ObservabilitySummary)
    def summary(
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        workflow_id: str | None = Query(None, min_length=1, max_length=128),
        window: dict = Depends(selected_window),
    ):
        return queries.summary(
            request.state.principal, project_id, workflow_id=workflow_id, **window
        )

    return router
