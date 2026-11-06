"""Task event replay uses existing durable event IDs and rechecks live authorization."""

import asyncio
import json
import time

from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from devpilot.auth.contracts import AuthenticationError, AuthorizationError


def event_response(request, sink, scope, authorize, *, after=0, follow=True):
    async def stream():
        sequence = after
        heartbeat = time.monotonic()
        while True:
            if await request.is_disconnected():
                return
            try:
                await run_in_threadpool(authorize)
            except (AuthenticationError, AuthorizationError):
                # Headers may already be sent. Stop without sending any more task data;
                # a reconnect gets the normal 401/403/404 response.
                return
            view = await run_in_threadpool(sink.result, scope, sequence)
            if view is None:
                return
            events = view["events"]
            for index, persisted in enumerate(events):
                try:
                    await run_in_threadpool(authorize)
                except (AuthenticationError, AuthorizationError):
                    return
                event = dict(persisted)
                sequence = event["sequence"]
                # Only the end of this snapshot carries its current result. Replaying
                # an old pause must not end a stream that has since resumed.
                if index == len(events) - 1:
                    event["result"] = {key: value for key, value in view.items() if key != "events"}
                yield (
                    f"id: {event['event_id']}\nevent: {event['event_type']}\n"
                    f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                )
            if (
                not follow
                or view["is_terminal"]
                or view["lifecycle"] in {"waiting_approval", "paused", "reconciliation_required"}
            ):
                return
            if time.monotonic() - heartbeat >= 15:
                yield ": keep-alive\n\n"
                heartbeat = time.monotonic()
            await asyncio.sleep(0.05)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Task-ID": scope.task_id,
        },
    )
