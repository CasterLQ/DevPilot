"""Aggregations over already authorized, latest-attempt event projections."""

import math
import sys
from collections import defaultdict

from devpilot.mcp_client import PROJECT_READ_ONLY_TOOLS

TERMINAL_STATUSES = {
    "COMPLETED": "task_completed",
    "ERROR": "task_failed",
    "CANCELLED": "task_cancelled",
}


def finite_nonnegative(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value <= sys.float_info.max
        and math.isfinite(value)
        and value >= 0
    )


def terminal_counts(events, prefix):
    counts = {
        "unit": "terminal_event",
        "total": len(events),
        "completed": 0,
        "failed": 0,
        "unclassified": 0,
    }
    for event in events:
        expected = "failed" if event["event_type"] == prefix + "_failed" else "succeeded"
        key = (
            ("failed" if expected == "failed" else "completed")
            if event["status"] == expected
            else "unclassified"
        )
        counts[key] += 1
    return counts


def usage_counts(events):
    values = [
        event["total_tokens"]
        for event in events
        if isinstance(event["total_tokens"], int)
        and not isinstance(event["total_tokens"], bool)
        and event["total_tokens"] >= 0
    ]
    return {
        "reported_total_tokens": sum(values) if values else None,
        "sample_count": len(values),
        "eligible_count": len(events),
        "coverage_unit": "role_terminal_event",
    }


def durations(values, eligible_count, measurement):
    samples = [value for value in values if finite_nonnegative(value)]
    try:
        total = math.fsum(samples) if samples else None
    except OverflowError:
        total = None
    mean = None
    if samples:
        scale = max(samples)
        mean = (
            scale * (math.fsum(value / scale for value in samples) / len(samples)) if scale else 0
        )
    return {
        "unit": "ms",
        "measurement": measurement,
        "sum_ms": total,
        "mean_ms": mean,
        "min_ms": min(samples) if samples else None,
        "max_ms": max(samples) if samples else None,
        "sample_count": len(samples),
        "eligible_count": eligible_count,
    }


def aggregate(tasks, events):
    tools = [event for event in events if event["event_type"] in {"tool_completed", "tool_failed"}]
    roles = [
        event for event in events if event["event_type"] in {"model_completed", "model_failed"}
    ]
    tool_counts = terminal_counts(tools, "tool")
    attribution = {"recorded_mcp": 0, "legacy_mcp": 0, "other": 0}
    for event in tools:
        if event["transport"] == "mcp" and event["server_id"]:
            key = "recorded_mcp"
        elif (
            event["transport"] is None
            and event["server_id"] is None
            and event["tool"] in PROJECT_READ_ONLY_TOOLS
        ):
            key = "legacy_mcp"
        else:
            key = "other"
        attribution[key] += 1
    tool_counts["attribution"] = attribution

    terminal_tasks = {
        task["task_id"]: task for task in tasks if task["status"] in TERMINAL_STATUSES
    }
    endings = {}
    for event in events:
        task = terminal_tasks.get(event["task_id"])
        if task is not None and event["event_type"] == TERMINAL_STATUSES[task["status"]]:
            # Input events are in durable sequence order. Use the latest matching terminal marker.
            endings[event["task_id"]] = event["timestamp"]
    walls = []
    for task_id, task in terminal_tasks.items():
        end = endings.get(task_id)
        start = task["started_at"]
        if finite_nonnegative(start) and finite_nonnegative(end) and end >= start:
            walls.append((end - start) * 1000)

    return {
        "coverage": {"task_count": len(tasks), "attempt_count": len(tasks)},
        "terminal_tools": tool_counts,
        "role_executions": terminal_counts(roles, "model"),
        "usage": usage_counts(roles),
        "durations": {
            "role_execution": durations(
                [
                    event["duration_ms"]
                    for event in roles
                    if event["measurement"] == "agent_run_including_tools"
                ],
                len(roles),
                "agent_run_including_tools",
            ),
            "tool_call": durations(
                [event["duration_ms"] for event in tools], len(tools), "tool_invocation"
            ),
            "task_wall_clock": durations(
                walls, len(terminal_tasks), "logical_task_created_to_terminal_event"
            ),
            "provider_request": None,
        },
    }


def trend(tasks, events, window):
    if not tasks:
        return {
            "time_basis": "task_started_at",
            "alignment": "unix_epoch_utc",
            "bucket_seconds": 3600,
            "buckets": [],
        }
    start = window["started_from"]
    end = window["started_before"]
    if start is None:
        start = min(task["started_at"] for task in tasks)
    if end is None:
        end = max(task["started_at"] for task in tasks) + 1
    # Integer epoch arithmetic avoids a spurious bucket or overflow at large finite query bounds.
    span = math.ceil(end) - math.floor(start)
    width = 3600 if span <= 48 * 3600 else 86400 * max(1, (span + 120 * 86400 - 1) // (120 * 86400))
    first = (math.floor(start) // width) * width
    by_bucket = defaultdict(list)
    task_bucket = {}
    for task in tasks:
        bucket = (math.floor(task["started_at"]) // width) * width
        by_bucket[bucket].append(task)
        task_bucket[task["task_id"]] = bucket
    event_buckets = defaultdict(list)
    for event in events:
        event_buckets[task_bucket[event["task_id"]]].append(event)
    buckets = []
    for index in range(max(1, (math.ceil(end) - first + width - 1) // width)):
        lower = first + index * width
        buckets.append(
            {
                "started_from": lower,
                "started_before": min(lower + width, end),
                **aggregate(by_bucket[lower], event_buckets[lower]),
            }
        )
    return {
        "time_basis": "task_started_at",
        "alignment": "unix_epoch_utc",
        "bucket_seconds": width,
        "buckets": buckets,
    }
