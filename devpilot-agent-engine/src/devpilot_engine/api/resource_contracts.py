"""Versioned control-to-engine resource requests; public callers never set scope."""

import ntpath
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from devpilot_engine.knowledge_limits import MAX_DOCUMENT_BYTES


class ResourceScope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=128)
    credential_id: str = Field(min_length=1, max_length=128)
    permission: Literal["resource:read", "resource:write", "mcp:check"]
    config_version: int = Field(ge=1)
    auth_version: int = Field(ge=1)


ALLOWED_DOCUMENT_EXTENSIONS = (
    ".md",
    ".txt",
    ".py",
    ".java",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".go",
    ".rs",
    ".c",
    ".cpp",
    ".h",
    ".sql",
    ".yaml",
    ".yml",
    ".json",
)


def filename(value):
    if (
        not value
        or len(value) > 128
        or len(value.encode("utf-8")) > 240
        or value.startswith(".")
        or value.endswith((".", " "))
        or re.search(r'[\x00-\x1f<>:"/\\|?*]', value)
        or ntpath.isreserved(value)
        or not value.lower().endswith(ALLOWED_DOCUMENT_EXTENSIONS)
    ):
        raise ValueError("INVALID_FILENAME")
    return value


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    filename: str
    content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=1, le=MAX_DOCUMENT_BYTES)
    _filename = field_validator("filename")(filename)


class ResourceCommand(ResourceScope):
    schema_version: Literal["1.0"]
    job_id: str = Field(pattern=r"^resource-[a-f0-9-]{36}$")
    action: Literal["UPLOAD", "DELETE", "REINDEX"]
    target_version: int = Field(ge=2)
    input: dict
    documents: list[Document] = Field(max_length=200)


class ResourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: dict
    input: dict
