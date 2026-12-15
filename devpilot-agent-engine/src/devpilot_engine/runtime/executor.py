"""Run an authorized execution under its lease and independent heartbeat."""

import json
import os
import threading
import uuid

from devpilot_engine.analysis.tracing import bind_traceparent
from devpilot_engine.runtime.authorization import authorize
from devpilot_engine.runtime.stub_executor import execute_stub


def execute(repository, fault=None):
    lease = repository.claim(worker_id="worker-" + str(uuid.uuid4()))
    if lease is None:
        return False
    command = json.loads(lease["command_json"])
    traceparent = (
        repository.get_traceparent(lease["execution_id"])
        if hasattr(repository, "get_traceparent")
        else None
    )
    with bind_traceparent(traceparent):
        return _execute_claimed(repository, lease, command, fault)


def _execute_claimed(repository, lease, command, fault):
    try:
        authorize(command)
    except ValueError:
        if repository.start(lease):
            repository.finish(lease, "cancelled")
        return True
    if not repository.start(lease):
        return True
    if fault == "after_start":
        os._exit(72)
    if os.getenv("DEVPILOT_EXECUTOR_MODE") == "agno":
        stopped = threading.Event()

        def heartbeat():
            while not stopped.wait(3):
                try:
                    if not repository.heartbeat(lease):
                        return
                    from datetime import datetime, timedelta, timezone

                    repository.emit(
                        lease,
                        "heartbeat",
                        {
                            "lease_expires_at": (
                                datetime.now(timezone.utc)
                                + timedelta(seconds=repository.lease_seconds)
                            )
                            .isoformat(timespec="microseconds")
                            .replace("+00:00", "Z")
                        },
                    )
                except Exception:
                    return

        monitor = threading.Thread(target=heartbeat, daemon=True)
        monitor.start()
        try:
            from devpilot_engine.runtime.analysis import AnalysisRuntime

            report = AnalysisRuntime.execute(command, lease, (repository, authorize))
            if fault == "after_native":
                os._exit(76)
            authorize(command)
            repository.finish(lease, report["outcome"], report_data=report)
        except ValueError as error:
            repository.finish(
                lease,
                "cancelled" if str(error) == "UNAUTHORIZED_EXECUTION" else "execution_error",
                error_code="ANALYSIS_VALIDATION_FAILED",
            )
        except Exception as error:
            import traceback

            from devpilot_engine.analysis.redaction import redact

            detail = redact(
                traceback.format_exc(),
                tuple(
                    os.getenv(key, "")
                    for key in (
                        "MODEL_API_KEY",
                        "GITHUB_READ_TOKEN",
                        "DEVPILOT_CONTROL_TOKEN",
                        "DEVPILOT_DB_PASSWORD",
                    )
                ),
            )
            print(
                json.dumps({"analysis_error": type(error).__name__, "detail": detail}), flush=True
            )
            repository.finish(lease, "execution_error", error_code="ANALYSIS_RUNTIME_ERROR")
        finally:
            stopped.set()
            monitor.join(timeout=4)
        return True
    return execute_stub(repository, lease, command, fault)
