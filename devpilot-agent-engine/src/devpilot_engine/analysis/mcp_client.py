import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from agno.tools.mcp import MCPTools
from jsonschema import ValidationError, validate
from mcp import MCPError, StdioServerParameters
from mcp.types import REQUEST_TIMEOUT

from devpilot_engine.analysis.repository import tool_error

PROJECT_MCP_SERVER_ID = "project-readonly"
PROJECT_READ_ONLY_TOOLS = frozenset(
    {
        "list_project_files",
        "read_project_file",
        "read_file_lines",
        "search_project_files",
        "grep_symbol",
        "find_references",
        "git_diff_summary",
        "get_project_summary",
        "github_recent_commits",
        "github_open_issues",
        "github_open_prs",
        "github_pr_diff",
    }
)


@asynccontextmanager
async def project_mcp(root: Path, repository: str = "", token: str = ""):
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "PATHEXT",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "PYTHONUTF8",
        }
    }
    if token:
        env["GITHUB_TOKEN"] = token
    args = ["-m", "devpilot_engine.analysis.mcp_server", "--workspace", str(root.resolve())]
    if repository:
        args.extend(["--repository", repository])
    params = StdioServerParameters(
        command=sys.executable,
        args=args,
        env=env,
    )
    tools = MCPTools(server_params=params, transport="stdio", timeout_seconds=30)
    try:
        await tools.__aenter__()
        if not tools.functions:
            raise RuntimeError("MCP discovery failed")
        yield tools
    finally:
        # __aenter__ may fail after the SDK already entered its transport.
        # Exit in this same task so its async cancellation scopes unwind correctly.
        await tools.__aexit__(*sys.exc_info())


async def call_tool(tools: MCPTools, name: str, arguments: dict) -> dict:
    if name not in tools.functions or not isinstance(arguments, dict):
        return tool_error("invalid_arguments")
    function = tools.functions[name]
    schema = {**function.parameters, "additionalProperties": False}
    try:
        validate(arguments, schema)
        if name in {"github_recent_commits", "github_open_issues", "github_open_prs"} and (
            type(arguments.get("limit", 5)) is not int
            or not 1 <= arguments.get("limit", 5) <= 20
        ):
            return tool_error("invalid_arguments")
        if name == "github_pr_diff" and (
            type(arguments.get("pr_number")) is not int
            or not 1 <= arguments["pr_number"] <= 10_000_000
        ):
            return tool_error("invalid_arguments")
    except (ValidationError, TypeError, ValueError):
        return tool_error("invalid_arguments")
    try:
        # Keep Agno's discovery/lifecycle, but read the SDK result before Agno converts
        # transport exceptions to text (which loses typed timeout/error information).
        result = await asyncio.wait_for(tools.session.call_tool_mcp(name, arguments), timeout=35)
        if result.is_error:
            return tool_error("unavailable")
        result = result.structured_content or (
            result.content[0].text
            if len(result.content) == 1 and hasattr(result.content[0], "text")
            else None
        )
        if isinstance(result, str):
            if len(result.encode("utf-8")) > 524288:
                return tool_error("unavailable")
            result = json.loads(result)
        # 512 KiB also accommodates JSON escaping/envelope for a 64 KiB UTF-8 file.
        if (
            not isinstance(result, dict)
            or len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 524288
        ):
            return tool_error("unavailable")
        return result
    except MCPError as error:
        return tool_error("timeout" if error.code == REQUEST_TIMEOUT else "unavailable")
    except TimeoutError:
        return tool_error("timeout")
    except Exception:
        return tool_error("unavailable")
