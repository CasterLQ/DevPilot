import json
from pathlib import Path

import httpx
import pytest

from devpilot.mcp_client import call_tool, project_mcp
from devpilot.mcp_server import WorkspaceFiles
from devpilot.repository import RepositoryReader


@pytest.mark.asyncio
async def test_actual_mcp_propagates_retry_bounded_http_failure(tmp_path):
    import sys

    from agno.tools.mcp import MCPTools
    from mcp import StdioServerParameters

    launcher = tmp_path / "launch_test_server.py"
    launcher.write_text(
        """import sys
from pathlib import Path
import httpx
from devpilot import mcp_server
from devpilot.repository import RepositoryReader
def handler(request):
    with (Path(sys.argv[2]) / "requests.txt").open("a") as output:
        output.write(request.method + " " + str(request.url.host) + "\\n")
    return httpx.Response(503,text="sensitive upstream diagnostic")
class TestReader(RepositoryReader):
    def __init__(self, repository, token=""):
        super().__init__(repository, token=token, transport=httpx.MockTransport(handler), backoff=0)
mcp_server.RepositoryReader = TestReader
mcp_server.main()
""",
        encoding="utf-8",
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(launcher), "--workspace", str(tmp_path), "--repository", "agno-agi/agno"],
    )
    async with MCPTools(server_params=params, transport="stdio") as tools:
        result = await call_tool(tools, "github_recent_commits", {"limit": 2})
        assert result["error"] == "unavailable"
        assert "sensitive" not in json.dumps(result)
    assert (tmp_path / "requests.txt").read_text().splitlines() == ["GET api.github.com"] * 2


def test_windows_alternate_data_stream_is_denied(tmp_path, monkeypatch):
    # The policy must reject ':' before querying NTFS, independently of host ADS support.
    assert "error" in WorkspaceFiles(tmp_path).read_project_file("guide.md:stream.txt")


@pytest.mark.integration
def test_project_knowledge_versions_and_same_filename_isolated(tmp_path):
    from devpilot.knowledge import ProjectKnowledge

    for name, body in [
        ("a", "Retry timeout 重试超时最多三次"),
        ("b", "Database transaction rollback 数据库事务失败回滚"),
    ]:
        docs = tmp_path / name
        docs.mkdir()
        (docs / "guide.md").write_text(body, encoding="utf-8")
        kb = ProjectKnowledge(docs, tmp_path / (name + "-vectors"), project_id=name)
        assert kb.reindex() == 1
        hits = kb.search(body)
        assert hits and all(h["project_id"] == name for h in hits)
        assert hits[0]["source"] == "guide.md"
        assert hits[0]["content_hash"]
        old = hits[0]["content_hash"]
        (docs / "guide.md").write_text(body + " updated policy", encoding="utf-8")
        kb.reindex()
        assert kb.search(body)[0]["content_hash"] != old
        (docs / "guide.md").unlink()
        kb.reindex()
        assert kb.search(body) == []


def test_project_registry_rejects_shared_vector_store(tmp_path):
    from devpilot.config import Settings
    from devpilot.projects import ProjectRegistry

    settings = Settings(_env_file=None, vector_dir=tmp_path / "vectors")
    file = tmp_path / "projects.json"
    file.write_text(
        json.dumps(
            [
                {
                    "project_id": "other",
                    "workspace_root": "work",
                    "knowledge_dir": "docs",
                    "vector_dir": "vectors",
                }
            ]
        )
    )
    with pytest.raises(ValueError, match="vector"):
        ProjectRegistry(settings.model_copy(update={"projects_file": file}))


@pytest.mark.asyncio
async def test_native_mcp_timeout_keeps_typed_error(tmp_path, monkeypatch):
    import sys

    from agno.tools.mcp import MCPTools
    from mcp import StdioServerParameters

    launcher = tmp_path / "slow_server.py"
    launcher.write_text(
        """import asyncio
from mcp.server.mcpserver import MCPServer
server = MCPServer("slow-test")
@server.tool()
def oversized() -> dict:
    return {"content": "x" * 524289}
@server.tool()
async def slow() -> dict:
    await asyncio.sleep(5)
    return {"done": True}
server.run()
""",
        encoding="utf-8",
    )
    params = StdioServerParameters(command=sys.executable, args=[str(launcher)])
    async with MCPTools(server_params=params, transport="stdio", timeout_seconds=30) as tools:
        original = tools.session.call_tool_mcp

        async def bounded_call(name, arguments):
            return await original(name, arguments, timeout=1 if name == "slow" else 30)

        monkeypatch.setattr(tools.session, "call_tool_mcp", bounded_call)
        assert (await call_tool(tools, "oversized", {}))["error"] == "unavailable"
        assert (await call_tool(tools, "slow", {}))["error"] == "timeout"


@pytest.mark.asyncio
async def test_mcp_unicode_payload_uses_utf8_size_and_rejects_oversized(tmp_path):
    (tmp_path / "guide.md").write_text("中" * 12000, encoding="utf-8")
    async with project_mcp(tmp_path) as tools:
        assert (await call_tool(tools, "read_project_file", {"path": "guide.md"}))[
            "content"
        ] == "中" * 12000
        (tmp_path / "guide.md").write_text("中" * 23000, encoding="utf-8")
        assert (await call_tool(tools, "read_project_file", {"path": "guide.md"}))[
            "error"
        ] == "access_denied"


@pytest.mark.integration
def test_knowledge_filters_before_document_limit(tmp_path):
    from devpilot.knowledge import ProjectKnowledge

    for n in range(200):
        (tmp_path / f"a{n:03}.py").write_text("pass")
    (tmp_path / "z-guide.md").write_text("Retry timeout 重试超时最多三次", encoding="utf-8")
    kb = ProjectKnowledge(tmp_path, tmp_path / "vectors")
    assert kb.reindex() == 1
    assert kb.search("Retry timeout 重试超时最多三次")


def test_github_only_get_allowlisted_host_bounded_results_and_pr_filter():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path.endswith("/commits"):
            return httpx.Response(
                200,
                json=[
                    {
                        "sha": "a" * 40,
                        "html_url": "https://github.com/agno-agi/agno/commit/" + "a" * 40,
                        "commit": {"message": "fix timeout"},
                    }
                ],
            )
        return httpx.Response(
            200,
            json=[
                {
                    "number": 1,
                    "title": "real issue",
                    "body": "x" * 10000,
                    "html_url": "https://github.com/agno-agi/agno/issues/1",
                    "state": "open",
                },
                {"number": 2, "title": "PR", "pull_request": {}, "state": "open"},
            ],
        )

    reader = RepositoryReader(
        "agno-agi/agno", token="test-placeholder", transport=httpx.MockTransport(handler)
    )
    assert reader.recent_commits(3)["items"][0]["sha"] == "a" * 40
    issues = reader.open_issues(3)
    assert len(issues["items"]) == 1
    assert len(issues["items"][0]["body"]) <= 1000
    assert all(r.method == "GET" and r.url.host == "api.github.com" for r in seen)
    assert "test-placeholder" not in json.dumps(issues)
    with pytest.raises(ValueError):
        RepositoryReader("https://evil.example/repo")


@pytest.mark.parametrize(
    "status,headers,code,calls",
    [
        (403, {"X-RateLimit-Remaining": "0"}, "rate_limited", 1),
        (302, {"location": "https://evil.example"}, "access_denied", 1),
        (503, {}, "unavailable", 2),
        (401, {}, "access_denied", 1),
    ],
)
def test_github_failure_classification_and_retry_limit(status, headers, code, calls):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, headers=headers, text="sensitive response that must not leak")

    result = RepositoryReader(
        "agno-agi/agno", transport=httpx.MockTransport(handler), backoff=0
    ).recent_commits(2)
    assert result["error"] == code
    assert len(seen) == calls
    assert "sensitive response" not in json.dumps(result)


def test_github_timeout_is_bounded():
    count = []

    def handler(request):
        count.append(1)
        raise httpx.ReadTimeout("private token must not leak")

    result = RepositoryReader(
        "agno-agi/agno", transport=httpx.MockTransport(handler), backoff=0
    ).open_issues(3)
    assert result["error"] == "timeout" and len(count) == 2


@pytest.mark.asyncio
async def test_workflow_github_mode_uses_mcp_sources_not_mock(tmp_path, monkeypatch):
    import devpilot.workflow as module
    from devpilot.config import Settings
    from devpilot.workflow import build_workflow

    original = module.call_tool

    async def tools(client, name, arguments):
        if name == "github_recent_commits":
            return {
                "mode": "github",
                "items": [
                    {
                        "sha": "a" * 40,
                        "source": "https://github.com/agno-agi/agno/commit/" + "a" * 40,
                        "message": "fix",
                    }
                ],
            }
        if name == "github_open_issues":
            return {
                "mode": "github",
                "items": [
                    {
                        "id": 1,
                        "title": "live issue",
                        "state": "open",
                        "body": "needs investigation",
                        "source": "https://github.com/agno-agi/agno/issues/1",
                    }
                ],
            }
        return await original(client, name, arguments)

    monkeypatch.setattr(module, "call_tool", tools)
    cfg = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "state.db").as_posix(),
        vector_dir=tmp_path / "vectors",
        github_repository="agno-agi/agno",
    )

    class Knowledge:
        def search(self, query):
            return [
                {
                    "source": "guide.md",
                    "evidence_id": "knowledge:default:guide.md:version1",
                    "content": "分析规范",
                    "score": 1.0,
                }
            ]

    result = await build_workflow(cfg, Knowledge()).arun("分析仓库", user_id="p13")
    assert result.content["repository_mode"] == "github"
    assert result.content["issues"][0]["evidence"][0].startswith("https://github.com/")
    assert not any("mock:issue" in ref for i in result.content["issues"] for ref in i["evidence"])
    assert "knowledge:default:guide.md:version1" in result.content["issues"][0]["evidence"]
    assert (
        result.content["evidence_catalog"]["knowledge:default:guide.md:version1"]["source"]
        == "guide.md"
    )
    assert {
        "search_project_files",
        "read_project_file",
        "github_recent_commits",
        "github_open_issues",
    } <= set(result.content["tools"])


@pytest.mark.asyncio
async def test_real_mcp_schema_discovery_and_safe_errors(tmp_path):
    (tmp_path / "guide.md").write_text("transaction rollback", encoding="utf-8")
    async with project_mcp(tmp_path) as tools:
        assert {"github_recent_commits", "github_open_issues"} <= set(tools.functions)
        assert (await call_tool(tools, "unknown", {}))["error"] == "invalid_arguments"
        assert (await call_tool(tools, "read_project_file", {"path": 1}))[
            "error"
        ] == "invalid_arguments"
        assert (await call_tool(tools, "read_project_file", {"path": "guide.md", "extra": True}))[
            "error"
        ] == "invalid_arguments"
        assert (await call_tool(tools, "github_recent_commits", {"limit": 0}))[
            "error"
        ] == "invalid_arguments"
        assert (await call_tool(tools, "github_recent_commits", {"limit": 2}))[
            "error"
        ] == "access_denied"
        assert (await call_tool(tools, "search_project_files", {"keyword": "rollback"}))["matches"]
        assert (await call_tool(tools, "read_project_file", {"path": "guide.md"}))[
            "content"
        ] == "transaction rollback"


def test_pruned_file_walk_and_windows_drive_relative_rejected(tmp_path, monkeypatch):
    (tmp_path / "guide.md").write_text("safe")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "secret.md").write_text("hidden dependency")

    def forbidden(*args, **kwargs):
        raise AssertionError("Unbounded rglob traversal used")

    monkeypatch.setattr(Path, "rglob", forbidden)
    assert WorkspaceFiles(tmp_path).list_project_files()["files"] == ["guide.md"]
    assert "error" in WorkspaceFiles(tmp_path).read_project_file("C:guide.md")
