from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Settings(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, hide_input_in_errors=True)
    model_provider: Literal["mock", "deepseek", "openai"] = "mock"
    model_id: str = "deepseek-flash"
    model_base_url: str = ""
    model_api_key: SecretStr = SecretStr("")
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
    memory_recall_limit: int = 5
    execution_guard: Callable[[str], Any] = Field(exclude=True)
    provider_recorder: Callable[..., None] = Field(exclude=True)
