"""Worker role entrypoint with compatible imports for existing operators."""

import argparse
import json
import os
import time

from devpilot_engine.messaging.connection import broker as broker
from devpilot_engine.messaging.consumer import consume as consume
from devpilot_engine.messaging.outbox import publish as publish
from devpilot_engine.runtime.authorization import authorize as authorize
from devpilot_engine.runtime.executor import execute as execute
from devpilot_engine.storage.database import migrate
from devpilot_engine.storage.execution_repository import ExecutionRepository


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--role", choices=["all", "consume", "execute", "publish", "reap"], default="all"
    )
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--fault",
        choices=["after_ack", "after_start", "after_finish", "after_confirm", "after_native"],
    )
    args = parser.parse_args()
    if os.getenv("DEVPILOT_EXECUTOR_MODE") not in {"stub", "agno"}:
        raise RuntimeError("Explicit stub or agno mode is required")
    migrate()
    repository = ExecutionRepository()
    last_checkpoint_prune = 0.0
    while True:
        try:
            if args.role in ("all", "consume"):
                consume(repository, fault=args.fault)
                consume(repository, "devpilot.execution-control.v1")
            if args.role in ("all", "execute"):
                execute(repository, args.fault)
            if args.role in ("all", "reap"):
                repository.reap()
                from devpilot_engine.runtime.quota import flush

                flush()
                if args.once or (time.monotonic() - last_checkpoint_prune) >= 60.0:
                    from devpilot_engine.storage.checkpoints import prune_expired_checkpoints

                    prune_expired_checkpoints()
                    last_checkpoint_prune = time.monotonic()
                if os.getenv("DEVPILOT_EXECUTOR_MODE") == "agno":
                    from devpilot_engine.storage.analysis import reconcile_native

                    reconcile_native()
            if args.role in ("all", "publish"):
                for _ in range(20):
                    if not publish(args.fault):
                        break
        except Exception as error:
            print(json.dumps({"worker_error": type(error).__name__}), flush=True)
        if args.once:
            break
        time.sleep(0.2)


if __name__ == "__main__":
    main()
