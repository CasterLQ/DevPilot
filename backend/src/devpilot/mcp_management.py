"""Read-only product views over the built-in, server-configured project MCP."""

import asyncio
import json
import sqlite3
import time
from time import perf_counter
from uuid import uuid4

from fastapi import HTTPException
from jsonschema import Draft7Validator

from devpilot.auth.policy import Policy
from devpilot.auth.service import AuthService
from devpilot.mcp_client import PROJECT_MCP_SERVER_ID, PROJECT_READ_ONLY_TOOLS, project_mcp
from devpilot.observability import redact
from devpilot.projects import ProjectRegistry


class MCPManagement:
    discovery_timeout = 10

    def __init__(self, settings):
        self.settings = settings
        self.registry = ProjectRegistry(settings)
        self.auth = AuthService(settings.db_file)
        self.policy = Policy(self.auth)
        self.discovery_slots = asyncio.Semaphore(2)
        self.secrets = tuple(
            value.get_secret_value()
            for value in (
                settings.model_api_key,
                settings.github_token,
                settings.github_write_token,
            )
        )
        with self.auth.connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS dp_mcp_checks (
                check_id TEXT PRIMARY KEY,user_id TEXT NOT NULL,project_id TEXT NOT NULL,
                server_id TEXT NOT NULL,status TEXT NOT NULL,checked_at REAL NOT NULL,
                duration_ms REAL NOT NULL,tool_count INTEGER NOT NULL,error_code TEXT)""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS dp_mcp_check_scope ON dp_mcp_checks(user_id,project_id,server_id,checked_at)"
            )

    def _project(
        self, principal, project_id, permission, server_id=PROJECT_MCP_SERVER_ID, conn=None
    ):
        self.policy.authorize(principal, project_id, permission, conn=conn)
        if server_id != PROJECT_MCP_SERVER_ID:
            raise HTTPException(404, "MCP server not found")
        try:
            return self.registry.get(project_id)
        except ValueError:
            raise HTTPException(404, "Project not found") from None

    def servers(self, principal, project_id):
        project = self._project(principal, project_id, "mcp.read")
        with self.auth.connect() as conn:
            conn.row_factory = sqlite3.Row
            previous = conn.execute(
                "SELECT check_id,server_id,status,checked_at,duration_ms,tool_count,error_code "
                "FROM dp_mcp_checks WHERE user_id=? AND project_id=? AND server_id=? "
                "ORDER BY checked_at DESC,check_id DESC LIMIT 1",
                (principal.user_id, project_id, PROJECT_MCP_SERVER_ID),
            ).fetchone()
        result = {
            "project_id": project_id,
            "servers": [
                {
                    "server_id": PROJECT_MCP_SERVER_ID,
                    "name": "Project read-only MCP",
                    "transport": "stdio",
                    "read_only": True,
                    "trust": "built_in",
                    "repository_configured": bool(project.github_repository),
                    "last_check": dict(previous) if previous else None,
                }
            ],
        }
        self._project(principal, project_id, "mcp.read")
        return result

    def _tools(self, functions, project):
        if set(functions) != PROJECT_READ_ONLY_TOOLS:
            raise ValueError("Unexpected MCP tool set")
        discovered = []
        for name in sorted(PROJECT_READ_ONLY_TOOLS):
            function = functions[name]
            schema = {**function.parameters, "additionalProperties": False}
            if name.startswith("github_"):
                schema = {
                    **schema,
                    "properties": {
                        **schema.get("properties", {}),
                        "limit": {
                            **schema.get("properties", {}).get("limit", {}),
                            "minimum": 1,
                            "maximum": 20,
                        },
                    },
                }
            Draft7Validator.check_schema(schema)
            discovered.append(
                {
                    "name": name,
                    "description": redact(function.description or "", self.secrets)[:1000],
                    "input_schema": redact(schema, self.secrets),
                    "read_only": True,
                    "configured_available": not name.startswith("github_")
                    or bool(project.github_repository),
                }
            )
        if len(json.dumps(discovered, ensure_ascii=False).encode("utf-8")) > 65536:
            raise ValueError("MCP discovery response exceeds limit")
        return discovered

    async def _discover(self, principal, project_id, server_id, permission):
        project = self._project(principal, project_id, permission, server_id)
        start = perf_counter()
        status, tools, error_code = "ok", [], None
        try:
            async with asyncio.timeout(self.discovery_timeout):
                async with self.discovery_slots:
                    self._project(principal, project_id, permission, server_id)
                    # Discovery does not need remote-read credentials or any write/model key.
                    async with project_mcp(
                        project.workspace_root, repository=project.github_repository, token=""
                    ) as discovered:
                        tools = self._tools(discovered.functions, project)
        except TimeoutError:
            status, error_code = "timeout", "discovery_timeout"
        except Exception:
            status, error_code = "unavailable", "discovery_failed"
        result = {
            "check_id": str(uuid4()),
            "server_id": server_id,
            "status": status,
            "checked_at": time.time(),
            "duration_ms": round((perf_counter() - start) * 1000, 3),
            "tool_count": len(tools),
            "error_code": error_code,
        }
        with self.auth.connect() as conn:
            self._project(principal, project_id, permission, server_id, conn=conn)
            conn.execute(
                "INSERT INTO dp_mcp_checks VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    result["check_id"],
                    principal.user_id,
                    project_id,
                    server_id,
                    result["status"],
                    result["checked_at"],
                    result["duration_ms"],
                    result["tool_count"],
                    result["error_code"],
                ),
            )
        self._project(principal, project_id, permission, server_id)
        return result, tools

    async def tools(self, principal, project_id, server_id):
        result, tools = await self._discover(principal, project_id, server_id, "mcp.read")
        if result["status"] != "ok":
            raise HTTPException(503, "MCP discovery unavailable; inspect latest check")
        return {"project_id": project_id, "server_id": server_id, "tools": tools, "check": result}

    async def check(self, principal, project_id, server_id):
        result, _ = await self._discover(principal, project_id, server_id, "mcp.check")
        return result

    def calls(
        self,
        principal,
        project_id,
        *,
        server_id=PROJECT_MCP_SERVER_ID,
        tool=None,
        task_id=None,
        limit=20,
        offset=0,
    ):
        parameters = {
            "user_id": principal.user_id,
            "project_id": project_id,
            "server_id": server_id,
            "tool": tool,
            "task_id": task_id,
            "limit": limit,
            "offset": offset,
        }
        tool_names = ",".join("'" + name + "'" for name in sorted(PROJECT_READ_ONLY_TOOLS))
        query = (
            """FROM dp_trace_events e JOIN dp_tasks t ON t.task_id=e.task_id
            WHERE t.user_id=:user_id AND t.project_id=:project_id
            AND json_extract(e.event,'$.user_id')=t.user_id
            AND json_extract(e.event,'$.project_id')=t.project_id
            AND json_extract(e.event,'$.task_id')=t.task_id
            AND json_extract(e.event,'$.event_type') IN ('tool_completed','tool_failed')
            AND EXISTS (SELECT 1 FROM dp_task_runs r WHERE r.task_id=t.task_id
                AND r.native_run_id=json_extract(e.event,'$.run_id')
                AND r.native_session_id=json_extract(e.event,'$.session_id')
                AND r.workflow_id=json_extract(e.event,'$.workflow_id')
                AND r.attempt_no=json_extract(e.event,'$.attempt_no'))
            AND ( (json_extract(e.event,'$.summary.transport')='mcp'
                    AND json_extract(e.event,'$.summary.server_id')=:server_id)
                OR (json_extract(e.event,'$.summary.transport') IS NULL
                    AND json_extract(e.event,'$.summary.server_id') IS NULL))
            AND (:tool IS NULL OR json_extract(e.event,'$.summary.tool')=:tool)
            AND (:task_id IS NULL OR t.task_id=:task_id)
        """
            + f" AND json_extract(e.event,'$.summary.tool') IN ({tool_names})"
        )
        with self.auth.connect() as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            self._project(principal, project_id, "mcp.read", server_id, conn)
            self.policy.authorize(
                principal, project_id, "tasks.read", owner_id=principal.user_id, conn=conn
            )
            total = conn.execute("SELECT COUNT(*) " + query, parameters).fetchone()[0]
            rows = conn.execute(
                "SELECT e.event "
                + query
                + " ORDER BY json_extract(e.event,'$.timestamp') DESC,e.event_id DESC LIMIT :limit OFFSET :offset",
                parameters,
            ).fetchall()
            items = []
            for row in rows:
                event = json.loads(row["event"])
                items.append(
                    {
                        "event_id": event["event_id"],
                        "task_id": event["task_id"],
                        "run_id": event["run_id"],
                        "project_id": project_id,
                        "attempt_no": event["attempt_no"],
                        "server_id": server_id,
                        "tool": event["summary"]["tool"],
                        "timestamp": event["timestamp"],
                        "status": "succeeded"
                        if event["event_type"] == "tool_completed"
                        else "failed",
                        "duration_ms": event["duration_ms"],
                        "attribution": "recorded_mcp"
                        if event["summary"].get("transport") == "mcp"
                        else "legacy_tool_name",
                    }
                )
        self._project(principal, project_id, "mcp.read", server_id)
        self.policy.authorize(principal, project_id, "tasks.read", owner_id=principal.user_id)
        return {"items": items, "total": total, "limit": limit, "offset": offset}
