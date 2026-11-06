"""Real localhost HTTP/SSE and durable task-trace acceptance; live is explicit."""

import argparse
import asyncio
import json
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
import uvicorn
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb

from devpilot.auth.service import AuthService
from devpilot.config import ARTIFACTS_DIR, ROOT, Settings
from devpilot.knowledge import ProjectKnowledge
from devpilot.main import create_app
from devpilot.observability import redact


async def run(args):
    root = args.directory
    workspace, docs = root / "workspace", root / "docs"
    workspace.mkdir()
    docs.mkdir()
    (workspace / "README.md").write_text(
        "Read-only analysis. Investigate retry and transaction reports before fixes.",
        encoding="utf-8",
    )
    if args.mode == "mock":
        shutil.copyfile(ROOT / "data/workspace/repo.json", workspace / "repo.json")
    (docs / "analysis-policy.md").write_text(
        "# 项目重试与分析规范\n请求超时最多重试三次，使用有界退避。结合本地规范分析GitHub最近提交和开放Issue时，只评估已采集样本，Issue描述须标记为报告待复现，提交修复需回归验证。每条建议引用采集来源，不虚构严重程度、代码验证或提交关联。",
        encoding="utf-8",
    )
    kwargs = dict(
        database_url="sqlite:///" + (root / "state.db").as_posix(),
        workspace_root=workspace,
        knowledge_dir=docs,
        vector_dir=root / "vectors",
        projects_file=None,
        github_repository=args.repository if args.mode == "live" else "",
    )
    cfg = (
        Settings(**kwargs)
        if args.mode == "live"
        else Settings(_env_file=None, model_provider="mock", **kwargs)
    )
    if args.mode == "live" and cfg.model_provider == "mock":
        raise ValueError("Live acceptance requires configured real model")
    assert ProjectKnowledge(docs, root / "vectors").reindex() == 1
    auth = AuthService(cfg.db_file)
    auth.create_user("p15-acceptance")
    auth.set_roles("p15-acceptance", "default", ["developer"])
    headers = {"Authorization": "Bearer " + auth.issue_token("p15-acceptance")}
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(cfg), log_config=None, log_level="critical", access_log=False, lifespan="off"
        )
    )
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(200):
            if server.started:
                break
            await asyncio.sleep(0.01)
        assert server.started
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}", timeout=240, headers=headers
        ) as client:
            owner = dict(user_id="p15-acceptance", project_id="default")
            capture = await client.post(
                "/devpilot/memories", json={**owner, "message": "记住报告使用 Markdown"}
            )
            capture.raise_for_status()
            assert capture.json()["memories"]
            knowledge = await client.post(
                "/devpilot/tasks",
                json={
                    **owner,
                    "message": "只根据项目文档，按我已保存的报告格式偏好解释请求超时后的重试规范。",
                },
            )
            knowledge.raise_for_status()
            knowledge = knowledge.json()
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.with_suffix(".progress.json").write_text(
                json.dumps(
                    redact(
                        {
                            "stage": "knowledge",
                            "model_mode": cfg.model_provider,
                            "knowledge": knowledge,
                        },
                        (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()),
                    ),
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            assert knowledge["task_completed"] and knowledge["content"]["route"] == "knowledge_only"
            assert knowledge["content"]["markdown"]
            events = []
            async with client.stream(
                "POST",
                "/devpilot/tasks",
                json={
                    **owner,
                    "message": "结合本地分析规范，分析配置仓库最近提交和开放Issue，给出有限近期样本中值得调查或回归验证的问题，逐项引用来源，不虚构复现。",
                    "stream": True,
                },
            ) as response:
                response.raise_for_status()
                assert response.headers["content-type"].startswith("text/event-stream")
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))
            assert (
                events[0]["event_type"] == "task_started"
                and events[-1]["event_type"] == "task_completed"
            )
            repository = events[-1]["result"]
            assert repository["task_completed"] and repository["content"]["repository_mode"] == (
                "github" if args.mode == "live" else "mock"
            )
            query = await client.get(f"/devpilot/tasks/{repository['task_id']}", params=owner)
            query.raise_for_status()
            query = query.json()
            assert repository["content"] == query["content"]
            assert [event["event_id"] for event in events] == [
                event["event_id"] for event in query["events"]
            ]
            tool_names = {
                event["summary"].get("tool")
                for event in events
                if event["event_type"] == "tool_completed"
            }
            required = {
                "search_project_knowledge",
                "collect_project_evidence",
                "get_project_summary",
                "search_project_files",
                "read_project_file",
            }
            if args.mode == "live":
                required |= {"github_recent_commits", "github_open_issues"}
                assert all(
                    any(
                        ref.startswith(f"https://github.com/{args.repository}/")
                        for ref in issue["evidence"]
                    )
                    for issue in query["content"]["issues"]
                )
            assert required <= tool_names
            assert any(
                event["event_type"] == "context_prepared" and event["source_refs"]
                for event in events
            )
            for params in (
                dict(user_id="other-user"),
                dict(user_id=owner["user_id"], project_id="other-project"),
            ):
                assert (
                    await client.get(f"/devpilot/tasks/{repository['task_id']}", params=params)
                ).status_code in {403, 404}
            # Insufficiency/error streaming is covered by deterministic tests, not forced here.
        fresh = SqliteDb(db_file=str(cfg.db_file))
        for result in (knowledge, repository):
            stored = fresh.get_session(
                result["session_id"], session_type=SessionType.WORKFLOW, user_id=owner["user_id"]
            )
            native = next(run for run in stored.runs if run.run_id == result["run_id"])
            assert redact(native.content) == result["content"]
        output = dict(
            model_mode=cfg.model_provider,
            repository_mode=query["content"]["repository_mode"],
            repository_fixture=json.loads((workspace / "repo.json").read_text(encoding="utf-8"))
            if args.mode == "mock"
            else None,
            knowledge=knowledge,
            repository=query,
            streamed_event_ids=[event["event_id"] for event in events],
            persistence_verified=True,
            scope_denials_verified=True,
            actual_http=True,
        )
        raw = json.dumps(output, ensure_ascii=False, indent=2)
        assert all(
            not key or key not in raw
            for key in (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value())
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(raw, encoding="utf-8")
    finally:
        server.should_exit = True
        await serving
        sock.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--repository", default="agno-agi/agno")
    parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "p15-http.json"))
    parser.add_argument("--directory", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.directory:
        asyncio.run(run(args))
        return
    with tempfile.TemporaryDirectory(prefix="devpilot-p15-") as folder:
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
            cfg = (
                Settings()
                if args.mode == "live"
                else Settings(_env_file=None, model_provider="mock")
            )
            detail = redact(
                (result.stdout + result.stderr).decode("utf-8", errors="replace")[-15000:],
                (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()),
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.with_suffix(".diagnostic.log").write_text(detail, encoding="utf-8")
            raise RuntimeError("P1.5 HTTP acceptance failed; see sanitized diagnostic")
    print("P1.5 actual HTTP/SSE/task trace acceptance passed:", args.mode)


if __name__ == "__main__":
    main()
