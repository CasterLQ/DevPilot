"""M2 controlled executor. Each role owns its AMQP connection in one thread."""

import argparse
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid

import pika
import pymysql
from devpilot_contracts import ContractError

from devpilot_engine.execution import ExecutionRepository, database, encode, migrate


def broker():
    return pika.BlockingConnection(
        pika.ConnectionParameters(
            host=os.environ["DEVPILOT_RABBIT_HOST"],
            port=int(os.getenv("DEVPILOT_RABBIT_PORT", "5672")),
            virtual_host="devpilot",
            credentials=pika.PlainCredentials(
                os.environ["DEVPILOT_RABBIT_USER"], os.environ["DEVPILOT_RABBIT_PASSWORD"]
            ),
            socket_timeout=4,
            stack_timeout=7,
            blocked_connection_timeout=5,
            heartbeat=30,
        )
    )


def authorize(command):
    request = urllib.request.Request(
        os.environ["DEVPILOT_CONTROL_URL"].rstrip("/") + "/internal/v1/executions/authorize",
        data=encode(command),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["DEVPILOT_CONTROL_TOKEN"],
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            if json.loads(response.read(4096)).get("authorized") is not True:
                raise ValueError("UNAUTHORIZED_EXECUTION")
    except urllib.error.HTTPError as error:
        if error.code < 500:
            raise ValueError("UNAUTHORIZED_EXECUTION") from None
        raise


def consume(repository, queue="devpilot.analysis.v1", fault=None):
    with broker() as connection:
        channel = connection.channel()
        channel.confirm_delivery()
        method, properties, wire = channel.basic_get(queue, auto_ack=False)
        if method is None:
            return False
        try:
            kind = (
                "cancel-requested"
                if queue == "devpilot.execution-control.v1"
                else "analysis-requested"
            )
            command = repository.validator.validate(kind, wire)
            existing = repository.get(command["execution_id"])
            # A duplicate can be acknowledged while the authority is offline, but cannot create/run a job.
            if existing is None or kind == "cancel-requested":
                authorize(command)
            repository.accept(command)
            channel.basic_ack(method.delivery_tag)
            if fault == "after_ack":
                os._exit(71)
        except (ContractError, ValueError):
            channel.basic_nack(method.delivery_tag, requeue=False)
        except (pymysql.MySQLError, urllib.error.URLError, TimeoutError):
            retries = int((properties.headers or {}).get("x-devpilot-retry", 0))
            if retries >= 3:
                channel.basic_nack(method.delivery_tag, requeue=False)
            else:
                route = (
                    "execution.cancel.requested.v1"
                    if kind == "cancel-requested"
                    else "analysis.requested.v1"
                )
                channel.basic_publish(
                    "devpilot.retry",
                    route,
                    wire,
                    pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=2,
                        message_id=properties.message_id,
                        headers={"x-devpilot-retry": retries + 1},
                    ),
                    mandatory=True,
                )
                channel.basic_ack(method.delivery_tag)
        return True


def execute(repository, fault=None):
    lease = repository.claim(worker_id="worker-" + str(uuid.uuid4()))
    if lease is None:
        return False
    command = json.loads(lease["command_json"])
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
    goal = command["payload"]["goal"]
    if "[stub:block]" in goal:
        for _ in range(30):
            time.sleep(0.2)
            if not repository.heartbeat(lease):
                return True
    outcome = "completed"
    if "[stub:insufficient]" in goal:
        outcome = "insufficient_evidence"
    elif "[stub:clarify]" in goal:
        outcome = "needs_clarification"
    elif "[stub:fail]" in goal:
        outcome = "execution_error"
    try:
        authorize(command)
    except ValueError:
        outcome = "cancelled"
    repository.finish(lease, outcome)
    if fault == "after_finish":
        os._exit(73)
    return True


def publish(fault=None):
    with database() as connection, connection.cursor() as cursor:
        cursor.execute("""SELECT * FROM engine_event WHERE (status='PENDING' AND available_at<=CURRENT_TIMESTAMP(6))
            OR (status='CLAIMED' AND claim_until<CURRENT_TIMESTAMP(6)) ORDER BY execution_id,sequence LIMIT 1 FOR UPDATE SKIP LOCKED""")
        row = cursor.fetchone()
        if row is None:
            return False
        token = str(uuid.uuid4())
        cursor.execute(
            "UPDATE engine_event SET status='CLAIMED',claim_token=%s,claim_until=TIMESTAMPADD(SECOND,15,CURRENT_TIMESTAMP(6)),attempts=attempts+1 WHERE message_id=%s",
            (token, row["message_id"]),
        )
        connection.commit()
    try:
        with broker() as connection:
            channel = connection.channel()
            channel.confirm_delivery()
            event = json.loads(row["wire"])
            channel.basic_publish(
                "devpilot.events",
                event["message_type"],
                row["wire"],
                pika.BasicProperties(
                    content_type="application/json", delivery_mode=2, message_id=row["message_id"]
                ),
                mandatory=True,
            )
        if fault == "after_confirm":
            os._exit(74)
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE engine_event SET status='SENT',claim_token=NULL,claim_until=NULL WHERE message_id=%s AND claim_token=%s",
                (row["message_id"], token),
            )
            connection.commit()
    except pika.exceptions.AMQPError:
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE engine_event SET status='PENDING',available_at=TIMESTAMPADD(SECOND,3,CURRENT_TIMESTAMP(6)),claim_token=NULL WHERE message_id=%s AND claim_token=%s",
                (row["message_id"], token),
            )
            connection.commit()
    return True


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
    while True:
        try:
            if args.role in ("all", "consume"):
                consume(repository, fault=args.fault)
                consume(repository, "devpilot.execution-control.v1")
            if args.role in ("all", "execute"):
                execute(repository, args.fault)
            if args.role in ("all", "reap"):
                repository.reap()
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
