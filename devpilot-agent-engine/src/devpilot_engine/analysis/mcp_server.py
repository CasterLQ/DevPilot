"""Read-only workspace tools served by the official MCP SDK v2."""

import argparse
import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from devpilot_engine.analysis.repository import RepositoryReader, tool_error

ALLOWED = {".md", ".txt", ".py", ".toml", ".json", ".yaml", ".yml"}
DENIED_PARTS = {".git", ".venv", "node_modules", "__pycache__"}


class WorkspaceFiles:
    def __init__(self, root: Path, max_bytes: int = 65536):
        self.root = root.resolve()
        self.max_bytes = max_bytes

    def _path(self, name: str) -> Path:
        raw = Path(name)
        if (
            raw.is_absolute()
            or raw.drive
            or ":" in name
            or ".." in raw.parts
            or any(p.startswith(".") or p in DENIED_PARTS for p in raw.parts)
        ):
            raise ValueError("File access denied")
        path = (self.root / raw).resolve()
        if (
            not path.is_relative_to(self.root)
            or not path.is_file()
            or path.suffix.lower() not in ALLOWED
        ):
            raise ValueError("File unavailable or extension denied")
        if path.stat().st_size > self.max_bytes:
            raise ValueError("File exceeds size limit")
        return path

    def read_project_file(self, path: str) -> dict:
        try:
            file = self._path(path)
            return {"path": path, "content": file.read_text(encoding="utf-8")}
        except (ValueError, OSError, UnicodeError):
            return {"error": "File unavailable, denied, oversized or not UTF-8"}

    def iter_files(self, extensions=None, limit=200):
        count = 0
        for directory, dirs, names in os.walk(self.root, followlinks=False):
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".")
                and d not in DENIED_PARTS
                and not (Path(directory) / d).is_symlink()
                and not (Path(directory) / d).is_junction()
                and (Path(directory) / d).resolve().is_relative_to(self.root)
            )
            for filename in sorted(names):
                if extensions is not None and Path(filename).suffix.lower() not in extensions:
                    continue
                name = (Path(directory) / filename).relative_to(self.root).as_posix()
                if (self.root / name).is_symlink():
                    continue
                try:
                    self._path(name)
                    yield name
                    count += 1
                except (ValueError, OSError):
                    continue
                if count >= limit:
                    return

    def list_project_files(self) -> dict:
        return {"files": list(self.iter_files()), "limit": 200}

    def search_project_files(self, keyword: str) -> dict:
        if not keyword.strip() or len(keyword) > 200:
            return {"error": "Keyword must contain 1-200 characters"}
        matches = []
        for name in self.list_project_files()["files"]:
            data = self.read_project_file(name)
            text = data.get("content", "")
            index = text.casefold().find(keyword.casefold())
            if index >= 0:
                matches.append({"path": name, "snippet": text[max(0, index - 80) : index + 200]})
        return {"matches": matches[:20], "limit": 20}

    def get_project_summary(self) -> dict:
        data = self.list_project_files()
        return {"name": self.root.name, "files": data["files"], "readonly": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--repository", default="")
    args = parser.parse_args()
    files = WorkspaceFiles(args.workspace)
    server = MCPServer("devpilot-mcp")
    repository = (
        RepositoryReader(args.repository, token=os.environ.get("GITHUB_TOKEN", ""))
        if args.repository
        else None
    )

    @server.tool()
    def github_recent_commits(limit: int = 5) -> dict:
        """Read recent commits from the server-configured GitHub repository, limit 1-20."""
        return repository.recent_commits(limit) if repository else tool_error("access_denied")

    @server.tool()
    def github_open_issues(limit: int = 5) -> dict:
        """Read open issues (excluding pull requests) from the configured repository, limit 1-20."""
        return repository.open_issues(limit) if repository else tool_error("access_denied")

    @server.tool()
    def list_project_files() -> dict:
        """List allowed text files inside the project workspace."""
        return files.list_project_files()

    @server.tool()
    def read_project_file(path: str) -> dict:
        """Read a relative project file, limited to 64 KiB."""
        result = files.read_project_file(path)
        return tool_error("access_denied") if "error" in result else result

    @server.tool()
    def search_project_files(keyword: str) -> dict:
        """Search text files for a literal keyword."""
        result = files.search_project_files(keyword)
        return tool_error("invalid_arguments") if "error" in result else result

    @server.tool()
    def get_project_summary() -> dict:
        """Get the project file inventory and read-only status."""
        return files.get_project_summary()

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
