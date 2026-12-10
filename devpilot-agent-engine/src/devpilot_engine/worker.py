"""Worker role entrypoint with compatible imports for existing operators."""

import argparse
import json
import os
import time

from devpilot_engine.messaging.connection import broker as broker
from devpilot_engine.messaging.consumer import consume as consume
from devpilot_engine.messaging.outbox import (
    process_publisher_events,
    reset_publisher_connection,
)
from devpilot_engine.messaging.outbox import publish as publish
from devpilot_engine.messaging.outbox_wake import OutboxWakeListener
from devpilot_engine.runtime.authorization import authorize as authorize
from devpilot_engine.runtime.executor import execute as execute
from devpilot_engine.storage.database import migrate
from devpilot_engine.storage.execution_repository import ExecutionRepository


def _env_float(name: str, default: float, minimum: float = 0.02) -> float:
    try:
        return max(minimum, float(os.getenv(name, str(default))))
    except ValueError:
        return default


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
    wake_listener = (
        OutboxWakeListener()
        if (not args.once and args.role in ("all", "publish"))
        else None
    )
    reaper_interval = _env_float("DEVPILOT_REAPER_POLL_INTERVAL_SEC", 2.0, minimum=0.2)
    publisher_wait = _env_float("DEVPILOT_PUBLISHER_WAIT_SEC", 0.25, minimum=0.02)
    worker_idle_sleep = _env_float("DEVPILOT_WORKER_IDLE_SLEEP_SEC", 0.15, minimum=0.02)
    if wake_listener is not None:
        wake_listener._ensure_connected()
    try:
        while True:
            did_work = False
            try:
                if args.role in ("all", "consume"):
                    for _ in range(20):
                        got_main = consume(repository, fault=args.fault)
                        got_ctrl = consume(repository, "devpilot.execution-control.v1")
                        if got_main or got_ctrl:
                            did_work = True
                        else:
                            break
                if args.role in ("all", "execute"):
                    if execute(repository, args.fault):
                        did_work = True
                if args.role in ("all", "reap"):
                    repository.reap()
                    from devpilot_engine.runtime.quota import flush

                    flush()
                    if args.once or (time.monotonic() - last_checkpoint_prune) >= 60.0:
                        from devpilot_engine.storage.checkpoints import (
                            prune_expired_checkpoints,
                        )

                        prune_expired_checkpoints()
                        last_checkpoint_prune = time.monotonic()
                    if os.getenv("DEVPILOT_EXECUTOR_MODE") == "agno":
                        from devpilot_engine.storage.analysis import reconcile_native

                        reconcile_native()
                if args.role in ("all", "publish"):
                    drained = 0
                    for _ in range(50):
                        if not publish(args.fault):
                            break
                        drained += 1
                    if drained >= 50:
                        did_work = True
            except Exception as error:
                print(json.dumps({"worker_error": type(error).__name__}), flush=True)
            if args.once:
                break
            if did_work:
                continue
            if args.role == "publish" and wake_listener is not None:
                process_publisher_events()
                wake_listener.wait(publisher_wait)
            elif args.role == "reap":
                time.sleep(reaper_interval)
            elif args.role == "execute":
                time.sleep(worker_idle_sleep)
            else:
                time.sleep(0.15)
    finally:
        if wake_listener is not None:
            wake_listener.close()
        reset_publisher_connection()


if __name__ == "__main__":
    main()
