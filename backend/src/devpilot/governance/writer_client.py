"""Launch the isolated writer MCP with only its database and write credential."""

import os
import sys

from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters

from devpilot.mcp_client import call_tool


def writer_environment(token):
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
    env["GITHUB_WRITE_TOKEN"] = token
    return env


async def writer_call(settings, repository, name, arguments, *, fixture_url=""):
    token = settings.github_write_token.get_secret_value()
    if not token:
        raise ValueError("Dedicated GitHub write token is not configured")
    args = [
        "-m",
        "devpilot.mcp_writer",
        "--database",
        str(settings.db_file),
        "--repository",
        repository,
    ]
    if fixture_url:
        args.extend(["--fixture-url", fixture_url])
    params = StdioServerParameters(command=sys.executable, args=args, env=writer_environment(token))
    async with MCPTools(server_params=params, transport="stdio", timeout_seconds=30) as tools:
        if set(tools.functions) != {"dispatch_github_issue", "reconcile_github_issue"}:
            raise RuntimeError("Writer MCP tool discovery mismatch")
        result = await call_tool(tools, name, arguments)
        if "error" in result:
            raise RuntimeError("Writer MCP call failed")
        return result
