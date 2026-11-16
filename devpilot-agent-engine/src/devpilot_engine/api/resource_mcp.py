"""Discovery and scoped terminal-call history for the built-in read-only MCP."""

import asyncio
import threading
import time
from pathlib import Path

from devpilot_engine.analysis.mcp_client import PROJECT_READ_ONLY_TOOLS, project_mcp
from devpilot_engine.runtime.resource_jobs import registered
from devpilot_engine.storage.database import database

DISCOVERY_SLOTS = threading.BoundedSemaphore(2)


async def _discover(record):
    async with asyncio.timeout(10):
        async with project_mcp(
            Path(record["workspace"]), record.get("github_repository", "")
        ) as tools:
            if set(tools.functions) != PROJECT_READ_ONLY_TOOLS:
                raise ValueError("UNEXPECTED_TOOL_SET")
            return [
                {
                    "name": name,
                    "description": tool.description,
                    "input_schema": {**tool.parameters, "additionalProperties": False},
                    "read_only": True,
                    "configured_available": not name.startswith("github_")
                    or bool(record.get("github_repository")),
                }
                for name, tool in sorted(tools.functions.items())
            ]


def discover(scope):
    if not DISCOVERY_SLOTS.acquire(blocking=False):
        raise ValueError("MCP_CHECK_BUSY")
    started = time.monotonic()
    try:
        record = registered(scope)
        try:
            tools = asyncio.run(_discover(record))
            status, code = "ok", None
        except TimeoutError:
            tools, status, code = [], "timeout", "discovery_timeout"
        except Exception:
            tools, status, code = [], "unavailable", "discovery_failed"
        return {
            "server_id": "project-readonly",
            "status": status,
            "tools": tools,
            "tool_count": len(tools),
            "checked_at": time.time(),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "error_code": code,
        }
    finally:
        DISCOVERY_SLOTS.release()


def history(scope, limit, offset, task_id=None):
    with database() as conn, conn.cursor() as cursor:
        where = "tenant_id=%s AND project_id=%s AND user_id=%s" + (
            " AND task_id=%s" if task_id else ""
        )
        params = (scope["tenant_id"], scope["project_id"], scope["user_id"]) + (
            (task_id,) if task_id else ()
        )
        cursor.execute("SELECT COUNT(*) AS total FROM m4_tool_call WHERE " + where, params)
        count = cursor.fetchone()["total"]
        cursor.execute(
            "SELECT event_id,execution_id,task_id,stage,tool,status,duration_ms,UNIX_TIMESTAMP(created_at) AS timestamp FROM m4_tool_call WHERE "
            + where
            + " ORDER BY created_at DESC,event_id DESC LIMIT %s OFFSET %s",
            params + (limit, offset),
        )
        items = cursor.fetchall()
    for item in items:
        item["timestamp"] = float(item["timestamp"])
        item.update(server_id="project-readonly", attribution="recorded_mcp")
    return {
        "items": items,
        "total": count,
        "limit": limit,
        "offset": offset,
        "coverage": "m4_terminal_events",
    }
