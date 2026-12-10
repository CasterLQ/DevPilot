"""Publish committed events with broker confirmation outside SQL transactions."""

import json
import os
from threading import RLock

import pika

from devpilot_engine.messaging.connection import broker
from devpilot_engine.storage.outbox import claim_event, complete_event, retry_event

_pub_lock = RLock()
_connection = None
_channel = None


def _ensure_channel():
    global _connection, _channel
    if (
        _connection is not None
        and _connection.is_open
        and _channel is not None
        and _channel.is_open
    ):
        return _channel
    reset_publisher_connection()
    _connection = broker()
    _channel = _connection.channel()
    _channel.confirm_delivery()
    return _channel


def reset_publisher_connection():
    """Close and clear the cached persistent AMQP publisher connection."""
    global _connection, _channel
    with _pub_lock:
        for handle in (_channel, _connection):
            if handle is not None:
                try:
                    if getattr(handle, "is_open", False):
                        handle.close()
                except Exception:
                    pass
        _channel = None
        _connection = None


def process_publisher_events():
    """Service AMQP heartbeats on idle ticks without blocking."""
    with _pub_lock:
        if _connection is not None and _connection.is_open:
            try:
                _connection.process_data_events(time_limit=0)
            except Exception:
                reset_publisher_connection()


def _publish_wire(row):
    event = json.loads(row["wire"])
    props = pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2,
        message_id=row["message_id"],
    )
    with _pub_lock:
        for attempt in range(2):
            try:
                channel = _ensure_channel()
                channel.basic_publish(
                    "devpilot.events",
                    event["message_type"],
                    row["wire"],
                    props,
                    mandatory=True,
                )
                return
            except pika.exceptions.AMQPError:
                reset_publisher_connection()
                if attempt == 1:
                    raise


def publish(fault=None):
    claimed = claim_event()
    if claimed is None:
        return False
    row, token = claimed
    try:
        _publish_wire(row)
        if fault == "after_confirm":
            os._exit(74)
        complete_event(row["message_id"], token)
    except pika.exceptions.AMQPError:
        retry_event(row["message_id"], token)
    return True
