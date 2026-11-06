"""Acceptance-only API/worker/writer entrypoints; faults never enter production settings."""

import argparse
import json
import os
import time
from pathlib import Path

from p2_common import configuration, seed
from p2_lifecycle import watch_owner


def main():
    watch_owner()
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--role", choices=["setup", "api", "worker", "writer"], required=True)
    parser.add_argument("--phase", default="normal")
    parser.add_argument("--fixture-url", default="")
    parser.add_argument("--task", default="")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    settings = configuration(args.directory)
    if args.role == "setup":
        result = seed(args.directory)
    elif args.role == "writer":
        from mcp.server.mcpserver import MCPServer

        from devpilot.github_writer import GithubIssueWriter

        writer = GithubIssueWriter(
            settings.db_file,
            settings.github_repository,
            settings.github_write_token.get_secret_value(),
            base_url=args.fixture_url,
            fixture=True,
        )
        # A real writer process dies after the actual HTTP side effect but before ledger commit.
        writer.store.record_result = lambda *a, **kw: os._exit(42)
        server = MCPServer("devpilot-acceptance-fault-writer")

        @server.tool()
        def dispatch_github_issue(action_id: str, permit: str) -> dict:
            return writer.dispatch(action_id, permit)

        @server.tool()
        def reconcile_github_issue(action_id: str, issue_number: int | None = None) -> dict:
            return writer.reconcile(action_id, issue_number)

        (args.directory / "writer-pid.json").write_text(
            json.dumps({"pid": os.getpid()}), encoding="utf-8"
        )
        server.run(transport="stdio")
        return
    else:
        from devpilot.governance.recovery import RecoveryService
        from devpilot.governance.writer_client import writer_call

        async def dispatch(cfg, repository, name, arguments):
            if args.phase == "before-dispatch" and name == "dispatch_github_issue":
                os._exit(41)
            if args.phase == "after-remote" and name == "dispatch_github_issue":
                import sys

                from agno.tools.mcp import MCPTools
                from mcp import StdioServerParameters

                from devpilot.governance.writer_client import writer_environment
                from devpilot.mcp_client import call_tool

                params = StdioServerParameters(
                    command=sys.executable,
                    args=[
                        __file__,
                        "--role",
                        "writer",
                        "--directory",
                        str(args.directory),
                        "--fixture-url",
                        args.fixture_url,
                    ],
                    env=writer_environment("fixture-write-token"),
                )
                async with MCPTools(
                    server_params=params, transport="stdio", timeout_seconds=30
                ) as tools:
                    await call_tool(tools, name, arguments)
                os._exit(42)
            return await writer_call(cfg, repository, name, arguments, fixture_url=args.fixture_url)

        if args.phase == "deadline":
            from devpilot.governance.execution import ExecutionStore

            stored = ExecutionStore(settings.db_file).action_by_task(args.task)
            deadline = stored["expires_at"] + 1

            def clock():
                return deadline
        else:
            clock = (lambda: time.time() + 62) if args.phase == "recover" else time.time
        service = RecoveryService(
            settings, writer=dispatch if args.fixture_url else None, clock=clock
        )
        if args.role == "worker":
            if args.phase == "race":
                (args.directory / f"race-ready-{os.getpid()}").touch()
                deadline = time.monotonic() + 25
                while not (args.directory / "race-start").exists():
                    if time.monotonic() > deadline:
                        raise TimeoutError("Race start timed out")
                    time.sleep(0.02)
                original_claim = service.execution.claim

                def synchronized_claim(*a, **kw):
                    result = original_claim(*a, **kw)
                    if result:
                        (args.directory / "race-claimed").write_text(
                            str(os.getpid()), encoding="utf-8"
                        )
                        while not (args.directory / "race-release").exists():
                            if time.monotonic() > deadline:
                                raise TimeoutError("Race release timed out")
                            time.sleep(0.02)
                    return result

                service.execution.claim = synchronized_claim
            try:
                result = service.advance(service.actor, args.task)
            except Exception as exc:
                from devpilot.governance.contracts import ConflictError

                if not isinstance(exc, ConflictError):
                    raise
                result = {"status": "CONFLICT", "error_type": type(exc).__name__}
            result = {"pid": os.getpid(), "task": result}
        else:
            import socket

            import uvicorn

            import devpilot.governance.api as api
            from devpilot.governance.approvals import ActionService

            if args.phase == "approval-wait":
                original = ActionService.propose

                def interrupted(self, *a, **kw):
                    original(self, *a, **kw)
                    os._exit(40)

                ActionService.propose = interrupted
            # Test-only dependency injection, production URL configuration stays fixed.
            api.RecoveryService = lambda cfg: service
            from devpilot.main import create_app

            app = create_app(settings)
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            (args.directory / "api-ready.json").write_text(
                json.dumps(
                    {"pid": os.getpid(), "url": f"http://127.0.0.1:{sock.getsockname()[1]}"}
                ),
                encoding="utf-8",
            )
            uvicorn.Server(
                uvicorn.Config(app, log_level="critical", access_log=False, lifespan="off")
            ).run(sockets=[sock])
            return
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
