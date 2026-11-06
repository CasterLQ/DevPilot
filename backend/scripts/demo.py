import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4

from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb

from devpilot.config import Settings
from devpilot.mcp_client import call_tool, project_mcp
from devpilot.workflow import build_workflow


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", choices=["analysis", "mcp", "session"])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    settings = Settings()
    if args.scenario == "mcp":
        async with project_mcp(settings.workspace_root) as tools:
            result = {
                "discovered": sorted(tools.functions),
                "search": await call_tool(tools, "search_project_files", {"keyword": "retry"}),
                "read": await call_tool(tools, "read_project_file", {"path": "README.md"}),
                "denied": await call_tool(tools, "read_project_file", {"path": "../secret.md"}),
            }
    else:
        session_id = str(uuid4())
        response = await build_workflow(settings).arun(
            "帮我分析仓库中最近的提交和未解决 Issue，结合技术文档，整理优先处理的三个问题",
            user_id="demo-user",
            session_id=session_id,
        )
        session_id = response.session_id
        result = {"session_id": session_id, "run_id": response.run_id, "report": response.content}
        if args.scenario == "session":
            fresh = SqliteDb(db_file=str(settings.db_file))
            stored = fresh.get_session(
                session_id, session_type=SessionType.WORKFLOW, user_id="demo-user"
            )
            assert stored and stored.runs
            assert (
                fresh.get_session(
                    session_id, session_type=SessionType.WORKFLOW, user_id="other-user"
                )
                is None
            )
            result["persistence"] = {"runs": len(stored.runs), "different_user_denied": True}
    content = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
    print(content)


if __name__ == "__main__":
    asyncio.run(main())
