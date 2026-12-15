"""Validate and durably accept commands before acknowledging RabbitMQ."""

import os
import urllib.error

import pika
import pymysql
from devpilot_contracts import ContractError

from devpilot_engine.analysis.tracing import bind_traceparent, format_traceparent, parse_traceparent
from devpilot_engine.messaging.connection import broker
from devpilot_engine.runtime.authorization import authorize


def _extract_traceparent(properties) -> str | None:
    headers = getattr(properties, "headers", None) or {}
    parsed = parse_traceparent(headers.get("traceparent"))
    return format_traceparent(*parsed) if parsed is not None else None


def consume(repository, queue="devpilot.analysis.v1", fault=None):
    with broker() as connection:
        channel = connection.channel()
        channel.confirm_delivery()
        method, properties, wire = channel.basic_get(queue, auto_ack=False)
        if method is None:
            return False
        traceparent = _extract_traceparent(properties)
        with bind_traceparent(traceparent):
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
                if traceparent is not None:
                    try:
                        repository.accept(command, traceparent=traceparent)
                    except TypeError:
                        repository.accept(command)
                else:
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
                    retry_headers = {"x-devpilot-retry": retries + 1}
                    if traceparent is not None:
                        retry_headers["traceparent"] = traceparent
                    channel.basic_publish(
                        "devpilot.retry",
                        route,
                        wire,
                        pika.BasicProperties(
                            content_type="application/json",
                            delivery_mode=2,
                            message_id=properties.message_id,
                            headers=retry_headers,
                        ),
                        mandatory=True,
                    )
                    channel.basic_ack(method.delivery_tag)
        return True
