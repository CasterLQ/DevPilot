"""Publish committed events with broker confirmation outside SQL transactions."""

import json
import os

import pika

from devpilot_engine.messaging.connection import broker
from devpilot_engine.storage.outbox import claim_event, complete_event, retry_event


def publish(fault=None):
    claimed = claim_event()
    if claimed is None:
        return False
    row, token = claimed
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
        complete_event(row["message_id"], token)
    except pika.exceptions.AMQPError:
        retry_event(row["message_id"], token)
    return True
