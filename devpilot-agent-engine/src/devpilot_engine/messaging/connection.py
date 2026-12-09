"""Each messaging role owns its AMQP connection on its calling thread."""

import os

import pika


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
