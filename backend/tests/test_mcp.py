import pytest

from devpilot.mcp_client import call_tool, project_mcp


@pytest.mark.asyncio
async def test_actual_mcp_discovery_call_and_error(tmp_path):
    (tmp_path / "guide.md").write_text("MCP real process", encoding="utf-8")
    async with project_mcp(tmp_path) as tools:
        assert {
            "read_project_file",
            "search_project_files",
            "list_project_files",
            "get_project_summary",
        } <= set(tools.functions)
        data = await call_tool(tools, "read_project_file", {"path": "guide.md"})
        assert data["content"] == "MCP real process"
        assert "error" in await call_tool(tools, "read_project_file", {"path": "../secret.md"})
