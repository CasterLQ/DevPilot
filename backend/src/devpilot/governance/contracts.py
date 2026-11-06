"""Public governance errors shared by storage and service adapters."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class GovernedTaskResult(BaseModel):
    """Business result is separate from the native workflow run status."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["github_issue"] = "github_issue"
    task_completed: bool = False
    outcome: Literal["completed", "failed", "cancelled"] | None = None
    native_status: str | None = None
    reason_code: str | None = None
    operation_state: str | None = None
    issue_number: int | None = None
    issue_url: str | None = None
    late_cancel: bool = False


class ConflictError(ValueError):
    """The request conflicts with a durable snapshot or state transition."""


class NotFoundError(LookupError):
    """The requested governance object does not exist."""
