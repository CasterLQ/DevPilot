"""Force an evidence gap with an explicitly controlled model; never labeled live."""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from agno.models.response import ModelResponse

from devpilot.config import Settings
from devpilot.mcp_client import call_tool, project_mcp
from devpilot.models import DemoModel
from devpilot.workflow import build_workflow


async def run(args):
    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        database_url="sqlite:///" + (args.directory / "state.db").as_posix(),
        vector_dir=args.directory / "vectors",
        projects_file=None,
        github_repository="",
    )
    calls, queries = [], []

    class Controlled(DemoModel):
        def invoke(self, messages, **kwargs):
            if self.role_name == "Reviewer":
                calls.append(1)
                return ModelResponse(
                    role="assistant",
                    content=json.dumps(
                        dict(
                            verdict="needs_evidence",
                            report=dict(issues=[], limitations=["Missing policy"]),
                            missing_evidence=["missing policy"],
                            retrieval_queries=["missing policy"],
                        )
                    ),
                )
            return super().invoke(messages, **kwargs)

    class Empty:
        def search(self, query):
            queries.append(query)
            return []

    with patch("devpilot.workflow.make_model", lambda settings, role: Controlled(role_name=role)):
        output = await build_workflow(cfg, Empty()).arun(
            "项目文档的重试规范？", user_id="p1-feedback", session_id="gap"
        )
    data = dict(
        model_mode="controlled_mock",
        review_calls=len(calls),
        supplement_queries=[q for q in queries if q == "missing policy"],
        report=output.content,
    )
    workspace = args.directory / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("Read-only retry policy fixture", encoding="utf-8")
    async with project_mcp(workspace) as tools:
        data["mcp"] = dict(
            discovered={name: function.parameters for name, function in tools.functions.items()},
            search=await call_tool(tools, "search_project_files", {"keyword": "retry"}),
            read=await call_tool(tools, "read_project_file", {"path": "README.md"}),
            denied=await call_tool(tools, "read_project_file", {"path": "../outside.md"}),
        )
    from devpilot.acceptance import validate_feedback

    validate_feedback(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--directory", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.directory:
        asyncio.run(run(args))
        return
    with tempfile.TemporaryDirectory(prefix="devpilot-p1-feedback-") as folder:
        result = subprocess.run(
            [
                sys.executable,
                __file__,
                "--output",
                str(args.output.resolve()),
                "--directory",
                folder,
            ],
            capture_output=True,
            timeout=120,
        )
        if result.returncode:
            raise RuntimeError("Controlled feedback acceptance failed")
    print("Bounded native Loop acceptance passed: controlled_mock")


if __name__ == "__main__":
    main()
