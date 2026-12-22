from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Settings(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, hide_input_in_errors=True)
    model_provider: Literal["mock", "deepseek", "openai"] = "mock"
    model_id: str = "deepseek-flash"
    model_base_url: str = ""
    model_api_key: SecretStr = SecretStr("")
    # Optional fast-tier model for Planner / Memory / ContextSummary / ToolCompression.
    fast_model_provider: Literal["", "mock", "deepseek", "openai"] = ""
    fast_model_id: str = ""
    fast_model_base_url: str = ""
    fast_model_api_key: SecretStr = SecretStr("")
    # Optional fallback model invoked when the primary provider exhausts transient retries.
    fallback_model_provider: Literal["", "mock", "deepseek", "openai"] = ""
    fallback_model_id: str = ""
    fallback_model_base_url: str = ""
    fallback_model_api_key: SecretStr = SecretStr("")
    model_max_retries: int = Field(default=2, ge=0, le=5)
    model_retry_base_seconds: float = Field(default=0.5, ge=0.0, le=10.0)
    model_retry_max_seconds: float = Field(default=8.0, ge=0.1, le=30.0)
    stream_chunk_chars: int = Field(default=120, ge=20, le=2048)
    stream_flush_interval_ms: int = Field(default=150, ge=20, le=2000)
    github_token: SecretStr = SecretStr("")
    workspace_root: Path
    knowledge_dir: Path
    vector_dir: Path
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dimensions: int = 384
    retrieval_min_score: float = 0.25
    context_token_budget: int = Field(default=12000, ge=256)
    context_compress_ratio: float = 0.8
    tool_result_token_budget: int = 2000
    model_max_output_tokens: int = 2048
    model_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    memory_recall_limit: int = 5
    execution_guard: Callable[[str], Any] = Field(exclude=True)
    provider_recorder: Callable[..., None] = Field(exclude=True)
