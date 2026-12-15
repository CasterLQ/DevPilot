"""Online control-plane authorization for execution boundaries."""

import json
import os
import urllib.error
import urllib.request

from devpilot_engine.analysis.tracing import current_traceparent
from devpilot_engine.serialization import encode


def authorize(command):
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + os.environ["DEVPILOT_CONTROL_TOKEN"],
    }
    traceparent = current_traceparent()
    if traceparent:
        headers["traceparent"] = traceparent
    request = urllib.request.Request(
        os.environ["DEVPILOT_CONTROL_URL"].rstrip("/") + "/internal/v1/executions/authorize",
        data=encode(command),
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            if json.loads(response.read(4096)).get("authorized") is not True:
                raise ValueError("UNAUTHORIZED_EXECUTION")
    except urllib.error.HTTPError as error:
        if error.code < 500:
            raise ValueError("UNAUTHORIZED_EXECUTION") from None
        raise
