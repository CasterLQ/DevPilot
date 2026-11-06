"""Run durable recovery scans in a separate, locally trusted process."""

import argparse
import time
from uuid import uuid4

from devpilot.config import Settings
from devpilot.governance.execution import ServiceActor
from devpilot.governance.recovery import RecoveryService


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=10)
    args = parser.parse_args(argv)
    if not 1 <= args.interval <= 300:
        parser.error("Poll interval must be 1-300 seconds")
    service = RecoveryService(Settings())
    actor = ServiceActor("worker-" + str(uuid4()))
    while True:
        results = service.recover_pending(actor)
        print(f"recovery scan: {len(results)} tasks advanced", flush=True)
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
