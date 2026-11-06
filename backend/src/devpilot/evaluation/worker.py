import argparse
import asyncio
import json
import os
from pathlib import Path


async def restore(path):
    from devpilot.config import Settings
    from devpilot.context.manager import ContextManager
    from devpilot.contracts import TaskScope
    from devpilot.evaluation.artifacts import atomic_json
    from devpilot.memory.service import MemoryService

    request = json.loads(path.read_text(encoding="utf-8"))
    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        model_api_key="",
        database_url=request["database_url"],
        context_token_budget=request["context_token_budget"],
    )
    manager = ContextManager(cfg, MemoryService(cfg).store)
    bundle = await manager.rebuild(
        TaskScope.model_validate(request["scope"]), request["snapshot_ref"]
    )
    atomic_json(Path(request["output"]), {"pid": os.getpid(), "bundle": bundle.model_dump()})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--request", type=Path)
    args = parser.parse_args()
    if args.restore:
        asyncio.run(restore(args.restore))
        return
    from devpilot.evaluation.adapters import execute_case
    from devpilot.evaluation.artifacts import seal, verify

    request = verify(args.request)
    directory = args.request.parent
    result = asyncio.run(
        execute_case(
            request["runtime"],
            directory,
            request["mode"],
            max_attempts=request["max_attempts"],
            max_tokens=request["max_tokens"],
        )
    )
    seal(directory / "execution.json", result)


if __name__ == "__main__":
    main()
