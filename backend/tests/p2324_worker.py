"""Isolated worker for real process-death recovery tests."""

import argparse
import json
import os
import time
from pathlib import Path

from devpilot.config import Settings
from devpilot.github_writer import GithubIssueWriter
from devpilot.governance.execution import ServiceActor
from devpilot.governance.recovery import RecoveryService
from devpilot.governance.writer_client import writer_call


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--phase", choices=["before-post", "after-post", "recover"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        github_repository="test-org/demo",
        github_write_token="fixture-write-token",
        database_url="sqlite:///" + args.database.as_posix(),
    )

    async def dispatch(settings, repository, name, arguments):
        if args.phase == "before-post" and name == "dispatch_github_issue":
            os._exit(31)
        if args.phase == "after-post" and name == "dispatch_github_issue":
            writer = GithubIssueWriter(
                settings.db_file,
                repository,
                "fixture-write-token",
                fixture=True,
                base_url=args.url,
            )
            writer.store.record_result = lambda *a, **kw: os._exit(32)
            writer.dispatch(arguments["action_id"], arguments["permit"])
            raise AssertionError("Expected worker termination after remote POST")
        return await writer_call(settings, repository, name, arguments, fixture_url=args.url)

    service = RecoveryService(
        settings,
        actor=ServiceActor("process-" + str(os.getpid())),
        writer=dispatch,
        clock=(lambda: time.time() + 62) if args.phase == "recover" else time.time,
    )
    print(os.getpid(), flush=True)
    result = service.advance(service.actor, args.task)
    args.output.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "status": result["status"],
                "outcome": result["outcome"],
                "native_status": result["native_status"],
                "run_id": result["run_id"],
                "task_id": result["task_id"],
                "issue_number": result["issue_number"],
            }
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
