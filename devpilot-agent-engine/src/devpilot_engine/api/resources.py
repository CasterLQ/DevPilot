"""Authenticated internal resource operations. Scope always comes from Java."""

import json
import urllib.error

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from devpilot_engine.api.resource_contracts import (
    ResourceCommand,
    ResourceRequest,
    ResourceScope,
    filename,
)
from devpilot_engine.runtime import resource_jobs


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    task_id: str | None = Field(default=None, min_length=1, max_length=128)


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=5)


def dispatch(operation, raw):
    try:
        request = ResourceRequest.model_validate_json(raw)
        scope = (
            (ResourceCommand if operation == "job" else ResourceScope)
            .model_validate(request.scope)
            .model_dump()
        )
        required = (
            "resource:write" if operation in ("job", "memory_upsert", "memory_delete") else None
        )
        if required and scope["permission"] != required:
            raise HTTPException(403, "RESOURCE_PERMISSION_REQUIRED")
        resource_jobs.authorize(scope)
        data = request.input
        if operation == "job":
            result = resource_jobs.accept(scope)
        elif operation in ("inventory", "document"):
            catalog = resource_jobs.inventory(scope)
            if operation == "inventory":
                result = {
                    "documents": [
                        {k: d[k] for k in ("filename", "content_hash", "size_bytes")}
                        for d in catalog
                    ]
                }
            else:
                name = filename(data["filename"])
                found = next((d for d in catalog if d["filename"] == name), None)
                if found is None:
                    raise HTTPException(404, "NOT_FOUND")
                result = {
                    "filename": name,
                    "content": found["content"],
                    "content_hash": found["content_hash"],
                }
        elif operation == "search":
            from devpilot_engine.runtime.resources import RuntimeKnowledge

            query = Search.model_validate(data)
            knowledge = RuntimeKnowledge(
                resource_jobs.registered(scope), scope["tenant_id"], scope["project_id"]
            )
            result = {"items": knowledge.search(query.query)[: query.limit]}
        elif operation == "memory_list":
            from devpilot_engine.api.resource_memory import listing

            page = Page.model_validate(data)
            result = listing(scope, page.limit, page.offset)
        elif operation in ("memory_upsert", "memory_delete"):
            from devpilot_engine.api.resource_memory import mutate

            result = mutate(scope, data, delete=operation == "memory_delete")
        elif operation == "mcp_discover":
            from devpilot_engine.api.resource_mcp import discover

            result = discover(scope)
        elif operation == "mcp_history":
            from devpilot_engine.api.resource_mcp import history

            page = Page.model_validate(data)
            result = history(scope, page.limit, page.offset, page.task_id)
        elif operation == "diagnostics":
            from devpilot_engine.api.diagnostics import read

            result = read(scope)
        else:
            raise HTTPException(404, "NOT_FOUND")
        resource_jobs.authorize(scope)
        return result
    except HTTPException:
        raise
    except urllib.error.HTTPError as error:
        raise HTTPException(403 if error.code < 500 else 503, "RESOURCE_NOT_AUTHORIZED") from None
    except (urllib.error.URLError, TimeoutError):
        raise HTTPException(503, "CONTROL_UNAVAILABLE") from None
    except (ValidationError, KeyError, UnicodeError, json.JSONDecodeError):
        raise HTTPException(422, "INVALID_RESOURCE_INPUT") from None
    except ValueError as error:
        code = str(error)
        status = (
            404
            if code == "MEMORY_NOT_FOUND"
            else 409
            if code
            in {
                "MEMORY_VERSION_CONFLICT",
                "MEMORY_REQUEST_CONFLICT",
                "MEMORY_EXISTS",
                "RESOURCE_JOB_CONFLICT",
                "MEMORY_REQUEST_BUSY",
                "MCP_CHECK_BUSY",
            }
            else 422
        )
        raise HTTPException(status, code if len(code) < 80 else "INVALID_RESOURCE_INPUT") from None
