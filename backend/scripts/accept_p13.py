"""Real GitHub MCP + optional real model acceptance, isolated from user task data."""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb

from devpilot.config import ARTIFACTS_DIR, Settings
from devpilot.knowledge import ProjectKnowledge
from devpilot.mcp_client import call_tool, project_mcp
from devpilot.workflow import build_workflow


async def run(args):
    with nullcontext(str(args.directory)) as folder:
        root = Path(folder)
        workspace = root / "workspace"
        docs = root / "docs"
        workspace.mkdir()
        docs.mkdir()
        (workspace / "README.md").write_text(
            "# Project analysis\nRead-only inspection. Investigate retry and transaction reports before proposing fixes.\n",
            encoding="utf-8",
        )
        (docs / "analysis-policy.md").write_text(
            "# 研发仓库分析规范\n分析GitHub最近提交和开放Issue时，区分报告描述和已验证事实。仅对采集的近期样本给出问题和建议，不虚构严重程度、提交关联或复现结果。所有结论引用实际Issue或Commit URL，缺证据时明确限制。",
            encoding="utf-8",
        )
        overrides = dict(
            database_url="sqlite:///" + (root / "state.db").as_posix(),
            workspace_root=workspace,
            knowledge_dir=docs,
            vector_dir=root / "vectors",
            github_repository=args.repository,
            projects_file=None,
        )
        cfg = (
            Settings(**overrides)
            if args.mode == "live"
            else Settings(_env_file=None, model_provider="mock", **overrides)
        )
        if args.mode == "live" and cfg.model_provider == "mock":
            raise ValueError("Live acceptance requires online model")
        async with project_mcp(
            workspace, repository=args.repository, token=cfg.github_token.get_secret_value()
        ) as tools:
            result = {
                "repository": args.repository,
                "discovered": sorted(tools.functions),
                "commits": await call_tool(tools, "github_recent_commits", {"limit": 5}),
                "issues": await call_tool(tools, "github_open_issues", {"limit": 5}),
                "search": await call_tool(tools, "search_project_files", {"keyword": "retry"}),
                "read": await call_tool(tools, "read_project_file", {"path": "README.md"}),
                "denied": await call_tool(tools, "read_project_file", {"path": "../outside.md"}),
            }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        for name in ("commits", "issues"):
            assert "error" not in result[name], f"GitHub {name} failed: {result[name].get('error')}"
            assert result[name]["mode"] == "github"
        assert result["commits"]["items"] and result["issues"]["items"], (
            "Selected sample must contain commits and actual Issues"
        )
        kb = ProjectKnowledge(docs, root / "vectors")
        kb.reindex()
        response = await build_workflow(cfg, kb).arun(
            "分析配置仓库最近提交和未解决Issue，结合本地分析规范，给出当前样本中值得优先调查的三个问题，逐项引用实际URL，不虚构代码验证。",
            user_id="p13-acceptance",
            session_id="analysis",
        )
        report = response.content
        assert report["repository_mode"] == "github" and report["mode"] == cfg.model_provider
        assert report["documents"]
        assert 1 <= len(report["issues"]) <= 3
        assert all(
            any(ref.startswith("https://github.com/") for ref in item["evidence"])
            for item in report["issues"]
        )
        stored = SqliteDb(db_file=str(cfg.db_file)).get_session(
            response.session_id, session_type=SessionType.WORKFLOW, user_id="p13-acceptance"
        )
        assert stored and stored.runs
        result.update(
            model_mode=cfg.model_provider,
            run_id=response.run_id,
            session_id=response.session_id,
            report=report,
            persistence_verified=True,
        )
        raw = json.dumps(result, ensure_ascii=False, indent=2)
        assert (
            not cfg.model_api_key.get_secret_value()
            or cfg.model_api_key.get_secret_value() not in raw
        )
        assert (
            not cfg.github_token.get_secret_value()
            or cfg.github_token.get_secret_value() not in raw
        )
        args.output.write_text(raw, encoding="utf-8")
        print(
            "Real GitHub MCP and analysis passed:",
            cfg.model_provider,
            "issues:",
            len(report["issues"]),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=["mock", "live"],
        default="mock",
        help="Both modes read real GitHub; live also calls configured model",
    )
    parser.add_argument("--repository", default="agno-agi/agno")
    parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "p13-github.json"))
    parser.add_argument("--directory", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.directory:
        asyncio.run(run(args))
        return
    # Parent owns temporary data; child exit releases all SDK SQLite/Lance handles on Windows.
    with tempfile.TemporaryDirectory(prefix="devpilot-p13-") as folder:
        result = subprocess.run(
            [
                sys.executable,
                __file__,
                "--mode",
                args.mode,
                "--repository",
                args.repository,
                "--output",
                str(args.output.resolve()),
                "--directory",
                folder,
            ],
            capture_output=True,
            timeout=360,
        )
        if result.returncode:
            detail = result.stderr.decode("utf-8", errors="replace")[-12000:]
            if args.mode == "live":
                settings = Settings()
                for key in (
                    settings.model_api_key.get_secret_value(),
                    settings.github_token.get_secret_value(),
                ):
                    if key:
                        detail = detail.replace(key, "[REDACTED]")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.with_suffix(".diagnostic.log").write_text(detail, encoding="utf-8")
            raise RuntimeError("P1.3 acceptance child failed; see sanitized diagnostic")
    print("P1.3 real GitHub MCP and analysis passed:", args.mode)


if __name__ == "__main__":
    main()
