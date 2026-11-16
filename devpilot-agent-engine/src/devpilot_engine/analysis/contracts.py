from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskScope(BaseModel):
    model_config = ConfigDict(frozen=True)
    tenant_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    session_id: str
    task_id: str


class MemoryCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["user_preference", "project_fact", "task_episode"]
    key: str = Field(min_length=1, max_length=128)
    value: str = Field(min_length=1, max_length=32000)
    scope: Literal["user", "project"]
    source_type: Literal["user_explicit", "task_execution"]
    source_ref: str = Field(min_length=1, max_length=256)
    source_quote: str = Field(max_length=2000)

    @model_validator(mode="after")
    def check_scope(self):
        if self.kind != "task_episode" and len(self.value) > 6000:
            raise ValueError("Memory value exceeds 6000 characters")
        if (self.kind == "user_preference") != (self.scope == "user"):
            raise ValueError("Invalid memory kind/scope")
        if self.kind != "task_episode" and self.source_type != "user_explicit":
            raise ValueError("Facts require explicit user source")
        return self


class MemoryRecord(MemoryCandidate):
    id: str
    version: int
    created_at: float
    updated_at: float
    expires_at: float | None = None


class TaskEpisode(BaseModel):
    task_id: str
    project_id: str
    goal: str
    outcome: Literal["completed", "failed", "insufficient_evidence"]
    summary: str
    evidence_refs: list[str]
    source_run_id: str
    updated_at: float


class ResolvedGoal(BaseModel):
    goal: str
    continuation_of: str | None = None
    needs_clarification: bool = False


class TaskResult(BaseModel):
    """Validate business completion separately from framework run completion."""

    model_config = ConfigDict(extra="allow")
    outcome: Literal["completed", "insufficient_evidence", "needs_clarification", "failed"]
    task_completed: bool
    route: Literal["memory_only", "knowledge_only", "repo_analysis"]
    task_id: str
    project_id: str
    review_rounds: int = Field(ge=0, le=2)
    issues: list[dict] = Field(default_factory=list)

    @model_validator(mode="after")
    def completion_matches_outcome(self):
        if self.task_completed != (self.outcome == "completed"):
            raise ValueError("Business completion contradicts outcome")
        return self
