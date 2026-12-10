"""Best-effort Redis Pub/Sub wake-up bus between engine event commits and outbox publisher.

MySQL `engine_event` remains the durable source of truth; this wake-up bus eliminates
the 200ms idle polling wait in `agent-publisher` when live tasks emit events, while
gracefully falling back to timed polling whenever Redis is unavailable or unconfigured.
"""

from __future__ import annotations

import os
import time
from threading import RLock
from typing import Any

CHANNEL = "devpilot:engine-outbox:v1"

_pub_lock = RLock()
_pub_client: Any = None
_pub_initialized = False


def _redis_params() -> dict[str, Any] | None:
    host = os.getenv("DEVPILOT_REDIS_HOST", "").strip()
    if not host:
        return None
    return {
        "host": host,
        "port": int(os.getenv("DEVPILOT_REDIS_PORT", "6379")),
        "password": os.getenv("DEVPILOT_REDIS_PASSWORD") or None,
    }


def _get_pub_client():
    global _pub_client, _pub_initialized
    params = _redis_params()
    if params is None:
        return None
    if _pub_initialized:
        return _pub_client
    with _pub_lock:
        if _pub_initialized:
            return _pub_client
        try:
            import redis

            _pub_client = redis.Redis(
                **params,
                socket_timeout=0.3,
                socket_connect_timeout=0.3,
                max_connections=8,
            )
        except Exception:
            _pub_client = None
        _pub_initialized = True
        return _pub_client


def notify_outbox_ready() -> bool:
    """Signal `agent-publisher` immediately after an `engine_event` transaction commits."""
    client = _get_pub_client()
    if client is None:
        return False
    try:
        client.publish(CHANNEL, "1")
        return True
    except Exception:
        return False


class OutboxWakeListener:
    """Persistent Redis Pub/Sub subscriber that wakes `agent-publisher` on commit signals."""

    def __init__(self, channel: str = CHANNEL):
        self.channel = channel
        self._client: Any = None
        self._pubsub: Any = None

    def _ensure_connected(self) -> bool:
        if self._pubsub is not None:
            return True
        params = _redis_params()
        if params is None:
            return False
        try:
            import redis

            client = redis.Redis(
                **params,
                socket_connect_timeout=1.0,
                socket_timeout=2.0,
            )
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            pubsub.subscribe(self.channel)
            self._client = client
            self._pubsub = pubsub
            return True
        except Exception:
            self.close()
            return False

    def wait(self, timeout_sec: float = 0.25) -> bool:
        """Wait up to `timeout_sec` for a wake signal; returns True if woken early."""
        timeout_sec = max(0.01, float(timeout_sec))
        if not self._ensure_connected():
            time.sleep(min(timeout_sec, 0.05))
            return False
        try:
            msg = self._pubsub.get_message(
                ignore_subscribe_messages=True, timeout=timeout_sec
            )
            if msg is None:
                return False
            # Coalesce any burst signals queued while draining.
            for _ in range(64):
                extra = self._pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=0.0
                )
                if extra is None:
                    break
            return True
        except Exception:
            self.close()
            time.sleep(min(timeout_sec, 0.05))
            return False

    def close(self) -> None:
        for handle in (self._pubsub, self._client):
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass
        self._pubsub = None
        self._client = None
