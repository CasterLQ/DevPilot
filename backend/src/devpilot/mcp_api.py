from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from devpilot.mcp_client import PROJECT_MCP_SERVER_ID

ReadOnlyTool = Literal[
    "get_project_summary",
    "list_project_files",
    "read_project_file",
    "search_project_files",
    "github_recent_commits",
    "github_open_issues",
]


class MCPCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=128)


def mcp_router(management):
    router = APIRouter(prefix="/devpilot/mcp", tags=["Trusted read-only MCP"])

    @router.get("/servers")
    def servers(request: Request, project_id: str = Query(..., min_length=1, max_length=128)):
        return management.servers(request.state.principal, project_id)

    @router.get("/servers/{server_id}/tools")
    async def tools(
        server_id: str, request: Request, project_id: str = Query(..., min_length=1, max_length=128)
    ):
        return await management.tools(request.state.principal, project_id, server_id)

    @router.post("/servers/{server_id}/check")
    async def check(server_id: str, body: MCPCheckRequest, request: Request):
        return await management.check(request.state.principal, body.project_id, server_id)

    @router.get("/calls")
    def calls(
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        server_id: Literal["project-readonly"] = PROJECT_MCP_SERVER_ID,
        tool: ReadOnlyTool | None = None,
        task_id: str | None = Query(None, min_length=1, max_length=128),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        return management.calls(
            request.state.principal,
            project_id,
            server_id=server_id,
            tool=tool,
            task_id=task_id,
            limit=limit,
            offset=offset,
        )

    return router
