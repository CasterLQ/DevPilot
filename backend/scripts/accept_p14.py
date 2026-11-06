"""Opt-in P1.4 acceptance: offline regression or real DeepSeek + read-only GitHub."""

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb

from devpilot.config import ARTIFACTS_DIR, ROOT, Settings
from devpilot.knowledge import ProjectKnowledge
from devpilot.workflow import build_workflow


async def run(args):
    root = args.directory
    workspace, docs = root / "workspace", root / "docs"
    workspace.mkdir()
    docs.mkdir()
    (workspace / "README.md").write_text(
        "Read-only project inspection. Investigate retry reports before proposing fixes.",
        encoding="utf-8",
    )
    if args.mode == "mock":
        shutil.copyfile(ROOT / "data/workspace/repo.json", workspace / "repo.json")
    (docs / "policy.md").write_text(
        "# 只读研发分析与重试规范\n项目请求超时后最多重试三次，使用有界退避。分析最近提交和开放Issue时区分报告与已验证事实，Issue需复现，提交修复需回归。仅对实际采集的近期样本给出调查建议，结论引用真实URL，不虚构严重程度、提交关联或源码验证。",
        encoding="utf-8",
    )
    cfg_args = dict(
        database_url="sqlite:///" + (root / "state.db").as_posix(),
        workspace_root=workspace,
        knowledge_dir=docs,
        vector_dir=root / "vectors",
        projects_file=None,
        github_repository=args.repository if args.mode == "live" else "",
    )
    cfg = (
        Settings(**cfg_args)
        if args.mode == "live"
        else Settings(_env_file=None, model_provider="mock", **cfg_args)
    )
    if args.mode == "live" and cfg.model_provider == "mock":
        raise ValueError("Live acceptance requires a real configured model")
    kb = ProjectKnowledge(docs, root / "vectors")
    assert kb.reindex() == 1
    flow = build_workflow(cfg, kb)
    results = {}
    outputs = []
    requests = [
        ("memory", "记住报告使用 Markdown"),
        ("knowledge", "只根据项目文档解释请求超时后的重试规范"),
        (
            "repository",
            "结合本地分析规范，分析仓库最近提交和开放Issue，给出近期样本值得调查或回归验证的问题，逐项引用来源，不虚构已复现事实。",
        ),
    ]
    for name, message in requests:
        output = await flow.arun(message, user_id="p14-acceptance", session_id=name)
        outputs.append(output)
        results[name] = output.content
    assert results["memory"]["route"] == "memory_only" and results["memory"]["task_completed"]
    assert results["knowledge"]["route"] == "knowledge_only"
    assert "Developer" not in results["knowledge"]["trace"]
    assert results["knowledge"]["task_completed"] and results["knowledge"]["documents"]
    assert results["knowledge"]["markdown"]
    assert (
        results["repository"]["route"] == "repo_analysis"
        and results["repository"]["task_completed"]
    )
    assert {"Research", "Developer", "Reviewer"} <= set(results["repository"]["trace"])
    assert results["repository"]["repository_mode"] == ("github" if args.mode == "live" else "mock")
    assert all(1 <= results[name]["review_rounds"] <= 2 for name in ("knowledge", "repository"))
    if args.mode == "live":
        assert all(
            any(
                ref.startswith("https://github.com/" + args.repository + "/")
                for ref in issue["evidence"]
            )
            for issue in results["repository"]["issues"]
        )

    class NoKnowledge:
        def search(self, query):
            return []

    empty = await build_workflow(cfg, NoKnowledge()).arun(
        "只根据项目文档解释不存在的专用协议，不得猜测。", user_id="p14-empty", session_id="empty"
    )
    results["insufficient"] = empty.content
    assert (
        not empty.content["task_completed"] and empty.content["outcome"] == "insufficient_evidence"
    )
    fresh = SqliteDb(db_file=str(cfg.db_file))
    for output in outputs:
        stored = fresh.get_session(
            output.session_id, session_type=SessionType.WORKFLOW, user_id="p14-acceptance"
        )
        assert stored and stored.runs[-1].content == output.content
    raw = json.dumps(
        dict(
            model_mode=cfg.model_provider,
            repository=args.repository if args.mode == "live" else "mock",
            persistence_verified=True,
            results=results,
        ),
        ensure_ascii=False,
        indent=2,
    )
    for key in (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()):
        assert not key or key not in raw
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(raw, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--repository", default="agno-agi/agno")
    parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "p14-acceptance.json"))
    parser.add_argument("--directory", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.directory:
        asyncio.run(run(args))
        return
    with tempfile.TemporaryDirectory(prefix="devpilot-p14-") as folder:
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
            timeout=600,
        )
        if result.returncode:
            detail = (result.stdout + result.stderr).decode("utf-8", errors="replace")[-15000:]
            cfg = (
                Settings()
                if args.mode == "live"
                else Settings(_env_file=None, model_provider="mock")
            )
            for key in (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()):
                if key:
                    detail = detail.replace(key, "[REDACTED]")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.with_suffix(".diagnostic.log").write_text(detail, encoding="utf-8")
            raise RuntimeError("P1.4 acceptance failed; see sanitized diagnostic")
    print("P1.4 acceptance passed:", args.mode)


if __name__ == "__main__":
    main()
