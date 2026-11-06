from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = ROOT.parent
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", extra="ignore", hide_input_in_errors=True
    )
    app_name: str = "DevPilot"
    model_provider: Literal["mock", "openai", "deepseek"] = "mock"
    model_id: str = "deepseek-flash"
    model_base_url: str = ""
    model_api_key: SecretStr = SecretStr("")
    database_url: str = ""
    workspace_root: Path = ROOT / "data/workspace"
    knowledge_dir: Path = ROOT / "data/knowledge"
    vector_dir: Path = ROOT / "data/vectors"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dimensions: int = 384
    retrieval_min_score: float = Field(default=0.25, ge=0, le=1)
    github_token: SecretStr = SecretStr("")
    github_write_token: SecretStr = SecretStr("")
    github_repository: str = ""
    context_token_budget: int = Field(default=12000, ge=256)
    context_compress_ratio: float = Field(default=0.8, gt=0, le=1)
    tool_result_token_budget: int = Field(default=2000, ge=128)
    model_max_output_tokens: int = Field(default=2048, ge=128)
    memory_recall_limit: int = Field(default=5, ge=1, le=10)
    projects_file: Path | None = None

    @field_validator("projects_file", mode="before")
    @classmethod
    def optional_projects(cls, value):
        return None if value == "" else value

    @model_validator(mode="after")
    def validate_online(self):
        if self.model_provider != "mock" and (
            not self.model_id or not self.model_api_key.get_secret_value()
        ):
            raise ValueError("MODEL_ID and MODEL_API_KEY are required for online MODEL_PROVIDER")
        if self.database_url and not self.database_url.startswith("sqlite:///"):
            raise ValueError("P0 DATABASE_URL supports sqlite:/// only")
        for field in ("workspace_root", "knowledge_dir", "vector_dir"):
            path = getattr(self, field)
            setattr(
                self, field, (ROOT / path).resolve() if not path.is_absolute() else path.resolve()
            )
        return self

    @property
    def db_file(self) -> Path:
        value = (
            self.database_url.removeprefix("sqlite:///")
            if self.database_url
            else "data/devpilot.db"
        )
        path = Path(value)
        return path if path.is_absolute() else ROOT / path
