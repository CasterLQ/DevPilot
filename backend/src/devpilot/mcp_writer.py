"""Separate stdio MCP server exposing only governed GitHub Issue dispatch."""

import argparse
import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from devpilot.github_writer import GithubIssueWriter


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--fixture-url", default="")
    args = parser.parse_args()
    writer = GithubIssueWriter(
        args.database,
        args.repository,
        os.environ.get("GITHUB_WRITE_TOKEN", ""),
        base_url=args.fixture_url or "https://api.github.com",
        fixture=bool(args.fixture_url),
    )
    server = MCPServer("devpilot-governed-writer")

    @server.tool()
    def dispatch_github_issue(action_id: str, permit: str) -> dict:
        """Consume a single-use permit for a frozen, approved GitHub Issue action."""
        result = writer.dispatch(action_id, permit)
        return {"state": result["state"], "result": result["result"]}

    @server.tool()
    def reconcile_github_issue(action_id: str, issue_number: int | None = None) -> dict:
        """Read the fixed repository and match a previously dispatched operation."""
        result = writer.reconcile(action_id, issue_number)
        return {"state": result["state"], "result": result["result"]}

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
