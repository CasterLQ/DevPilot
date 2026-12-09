"""Read-only workspace and repository exploration tools served by the official MCP SDK v2."""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from devpilot_engine.analysis.guardrails import sanitize_untrusted_text
from devpilot_engine.analysis.repository import RepositoryReader, tool_error

ALLOWED = {
    ".md",
    ".txt",
    ".py",
    ".java",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".go",
    ".rs",
    ".sql",
    ".xml",
    ".toml",
    ".json",
    ".yaml",
    ".yml",
    ".sh",
}
DENIED_PARTS = {".git", ".venv", "node_modules", "__pycache__", "target", "dist", "build"}
MAX_LINE_READ_FILE_BYTES = 524288
MAX_LINES_PER_READ = 200
_SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9_./~^]{1,64}$")
_SAFE_SYMBOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.$]{0,127}$")


def _definition_regex(symbol: str) -> re.Pattern[str]:
    escaped = re.escape(symbol)
    return re.compile(
        rf"^\s*(?:"
        rf"(?:async\s+)?def\s+{escaped}\b"
        rf"|class\s+{escaped}\b"
        rf"|(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+{escaped}\b"
        rf"|(?:export\s+)?(?:interface|type|enum|const|let)\s+{escaped}\b"
        rf"|(?:public|private|protected)?\s*(?:static\s+)?(?:final\s+)?(?:abstract\s+)?(?:class|interface|record|enum)\s+{escaped}\b"
        rf"|(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?[A-Za-z0-9_<>,\[\]\s]+\s+{escaped}\s*\("
        rf"|func\s+(?:\([^)]+\)\s*)?{escaped}\b"
        rf")"
    )


class WorkspaceFiles:
    def __init__(self, root: Path, max_bytes: int = 65536):
        self.root = root.resolve()
        self.max_bytes = max_bytes

    def _path(self, name: str, *, max_bytes: int | None = None) -> Path:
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
        limit = self.max_bytes if max_bytes is None else max_bytes
        if path.stat().st_size > limit:
            raise ValueError("File exceeds size limit")
        return path

    def read_project_file(self, path: str) -> dict:
        try:
            file = self._path(path)
            content = file.read_text(encoding="utf-8")
            cleaned, findings = sanitize_untrusted_text(content, f"file:{path}", self.max_bytes)
            result = {"path": path, "content": cleaned, "evidence_id": f"file:{path}"}
            if findings:
                result["security_alerts"] = [f.to_dict() for f in findings]
            return result
        except (ValueError, OSError, UnicodeError):
            return {"error": "File unavailable, denied, oversized or not UTF-8"}

    def read_file_lines(self, path: str, start_line: int = 1, end_line: int = 120) -> dict:
        if (
            type(start_line) is not int
            or type(end_line) is not int
            or start_line < 1
            or end_line < start_line
            or end_line - start_line + 1 > MAX_LINES_PER_READ
        ):
            return {"error": "Invalid line range (1..200 lines per read)"}
        try:
            file = self._path(path, max_bytes=MAX_LINE_READ_FILE_BYTES)
            lines = file.read_text(encoding="utf-8").splitlines()
        except (ValueError, OSError, UnicodeError):
            return {"error": "File unavailable, denied, oversized or not UTF-8"}
        total_lines = len(lines)
        if total_lines == 0:
            return {
                "path": path,
                "start_line": 1,
                "end_line": 0,
                "total_lines": 0,
                "evidence_id": f"file:{path}:L1-L0",
                "content": "",
            }
        actual_start = min(start_line, total_lines)
        actual_end = min(end_line, total_lines)
        snippet = "\n".join(
            f"L{idx}: {lines[idx - 1]}" for idx in range(actual_start, actual_end + 1)
        )
        evidence_id = f"file:{path}:L{actual_start}-L{actual_end}"
        cleaned, findings = sanitize_untrusted_text(snippet, evidence_id, 32768)
        result = {
            "path": path,
            "start_line": actual_start,
            "end_line": actual_end,
            "total_lines": total_lines,
            "evidence_id": evidence_id,
            "content": cleaned,
        }
        if findings:
            result["security_alerts"] = [f.to_dict() for f in findings]
        return result

    def iter_files(self, extensions=None, limit=200, *, max_bytes: int | None = None):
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
                    self._path(name, max_bytes=max_bytes)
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
        alerts = []
        for name in self.list_project_files()["files"]:
            data = self.read_project_file(name)
            text = data.get("content", "")
            index = text.casefold().find(keyword.casefold())
            if index >= 0:
                matches.append(
                    {
                        "path": name,
                        "evidence_id": f"file:{name}",
                        "snippet": text[max(0, index - 80) : index + 200],
                    }
                )
                alerts.extend(data.get("security_alerts", []))
        result = {"matches": matches[:20], "limit": 20}
        if alerts:
            result["security_alerts"] = alerts[:20]
        return result

    def grep_symbol(self, symbol: str, file_glob: str = "") -> dict:
        clean = symbol.strip()
        if not _SAFE_SYMBOL_RE.fullmatch(clean):
            return {"error": "Invalid symbol identifier"}
        if file_glob and (len(file_glob) > 80 or ".." in file_glob or "/" in file_glob):
            return {"error": "Invalid file glob"}
        pattern = _definition_regex(clean)
        definitions = []
        alerts = []
        for name in self.iter_files(limit=300, max_bytes=MAX_LINE_READ_FILE_BYTES):
            if file_glob and not fnmatch.fnmatch(Path(name).name, file_glob):
                continue
            try:
                lines = self._path(name, max_bytes=MAX_LINE_READ_FILE_BYTES).read_text(
                    encoding="utf-8"
                ).splitlines()
            except (ValueError, OSError, UnicodeError):
                continue
            for idx, line in enumerate(lines, start=1):
                if pattern.search(line):
                    end_line = min(len(lines), idx + 8)
                    snippet = "\n".join(
                        f"L{n}: {lines[n - 1]}" for n in range(idx, end_line + 1)
                    )
                    ev_id = f"file:{name}:L{idx}-L{end_line}"
                    safe_snip, findings = sanitize_untrusted_text(snippet, ev_id, 1500)
                    alerts.extend(f.to_dict() for f in findings)
                    definitions.append(
                        {
                            "path": name,
                            "line": idx,
                            "end_line": end_line,
                            "evidence_id": ev_id,
                            "signature": line.strip()[:200],
                            "snippet": safe_snip,
                        }
                    )
                    if len(definitions) >= 20:
                        break
            if len(definitions) >= 20:
                break
        result = {"symbol": clean, "definitions": definitions, "limit": 20}
        if alerts:
            result["security_alerts"] = alerts[:20]
        return result

    def find_references(self, symbol: str, limit: int = 20) -> dict:
        clean = symbol.strip()
        if not _SAFE_SYMBOL_RE.fullmatch(clean) or type(limit) is not int or not 1 <= limit <= 50:
            return {"error": "Invalid symbol or limit"}
        pattern = re.compile(rf"\b{re.escape(clean)}\b")
        references = []
        alerts = []
        for name in self.iter_files(limit=300, max_bytes=MAX_LINE_READ_FILE_BYTES):
            try:
                lines = self._path(name, max_bytes=MAX_LINE_READ_FILE_BYTES).read_text(
                    encoding="utf-8"
                ).splitlines()
            except (ValueError, OSError, UnicodeError):
                continue
            for idx, line in enumerate(lines, start=1):
                if pattern.search(line):
                    ev_id = f"file:{name}:L{idx}-L{idx}"
                    safe_line, findings = sanitize_untrusted_text(line.strip(), ev_id, 300)
                    alerts.extend(f.to_dict() for f in findings)
                    references.append(
                        {
                            "path": name,
                            "line": idx,
                            "evidence_id": ev_id,
                            "snippet": safe_line,
                        }
                    )
                    if len(references) >= limit:
                        break
            if len(references) >= limit:
                break
        result = {"symbol": clean, "references": references, "limit": limit}
        if alerts:
            result["security_alerts"] = alerts[:20]
        return result

    def git_diff_summary(self, base_ref: str = "HEAD~1", target_ref: str = "HEAD") -> dict:
        for ref in (base_ref, target_ref):
            if (
                not isinstance(ref, str)
                or ref.startswith("-")
                or ".." in ref
                or not _SAFE_GIT_REF_RE.fullmatch(ref)
            ):
                return {"error": "Invalid git reference"}
        if not (self.root / ".git").exists():
            return {"git_available": False, "reason": "Workspace is not a git repository"}
        try:
            stat = subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.root),
                    "diff",
                    "--no-ext-diff",
                    "--stat",
                    f"{base_ref}..{target_ref}",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if stat.returncode != 0:
                return {"git_available": False, "reason": "Unable to compute git diff for refs"}
            diff = subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.root),
                    "diff",
                    "--no-ext-diff",
                    "--unified=3",
                    f"{base_ref}..{target_ref}",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return {"git_available": False, "reason": "Git command unavailable or timed out"}

        source_id = f"git:diff:{base_ref}..{target_ref}"
        cleaned_patch, findings = sanitize_untrusted_text(diff.stdout, source_id, 32768)
        result = {
            "git_available": True,
            "base_ref": base_ref,
            "target_ref": target_ref,
            "evidence_id": source_id,
            "stat": stat.stdout[:4096],
            "patch": cleaned_patch,
            "patch_truncated": len(diff.stdout) > len(cleaned_patch),
        }
        if findings:
            result["security_alerts"] = [f.to_dict() for f in findings]
        return result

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
    def github_open_prs(limit: int = 5) -> dict:
        """Read open pull requests from the server-configured GitHub repository, limit 1-20."""
        return repository.open_pull_requests(limit) if repository else tool_error("access_denied")

    @server.tool()
    def github_pr_diff(pr_number: int) -> dict:
        """Read pull request metadata and bounded file diffs from the configured GitHub repository."""
        return (
            repository.pull_request_detail(pr_number)
            if repository
            else tool_error("access_denied")
        )

    @server.tool()
    def list_project_files() -> dict:
        """List allowed text and source code files inside the project workspace."""
        return files.list_project_files()

    @server.tool()
    def read_project_file(path: str) -> dict:
        """Read a relative project file, limited to 64 KiB."""
        result = files.read_project_file(path)
        return tool_error("access_denied") if "error" in result else result

    @server.tool()
    def read_file_lines(path: str, start_line: int = 1, end_line: int = 120) -> dict:
        """Read a bounded 1..200 line range of a project source file with line-numbered citations."""
        result = files.read_file_lines(path, start_line=start_line, end_line=end_line)
        return tool_error("access_denied") if "error" in result else result

    @server.tool()
    def search_project_files(keyword: str) -> dict:
        """Search text and source files for a literal keyword."""
        result = files.search_project_files(keyword)
        return tool_error("invalid_arguments") if "error" in result else result

    @server.tool()
    def grep_symbol(symbol: str, file_glob: str = "") -> dict:
        """Find function, class, interface, or method definitions matching a symbol name."""
        result = files.grep_symbol(symbol, file_glob=file_glob)
        return tool_error("invalid_arguments") if "error" in result else result

    @server.tool()
    def find_references(symbol: str, limit: int = 20) -> dict:
        """Find word-boundary references and call sites of a symbol across workspace source files."""
        result = files.find_references(symbol, limit=limit)
        return tool_error("invalid_arguments") if "error" in result else result

    @server.tool()
    def git_diff_summary(base_ref: str = "HEAD~1", target_ref: str = "HEAD") -> dict:
        """Read a bounded git diff between two local refs when the workspace is a git repository."""
        result = files.git_diff_summary(base_ref=base_ref, target_ref=target_ref)
        return tool_error("invalid_arguments") if "error" in result else result

    @server.tool()
    def get_project_summary() -> dict:
        """Get the project file inventory and read-only status."""
        return files.get_project_summary()

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
