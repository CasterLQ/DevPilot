from pydantic import BaseModel, Field


class ProtectedContext(BaseModel):
    goal: str
    constraints: list[str] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)
    todos: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class ContextManifest(BaseModel):
    role: str
    memory_ids: list[str] = Field(default_factory=list)
    source_refs: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    estimated_tokens: int = 0
    tokens_before_compression: int = 0
    compression_saved_tokens: int = 0
    cacheable_prefix_tokens: int = 0
    prefix_hash: str = ""
    masked_observations: int = 0
    tokenizer_backend: str = ""
    count_method: str = "Local tokenizer estimate; not provider billing"
    category_estimates: dict[str, int] = Field(default_factory=dict)
    decisions: list[dict] = Field(default_factory=list)
    summary_version: int = 2


class ContextBundle(BaseModel):
    protected: ProtectedContext
    payload: dict
    manifest: ContextManifest
    estimated_tokens: int
    snapshot_ref: str = ""
    memory_fingerprint: str = ""
