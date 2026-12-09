"""Append an immutable event inside the execution transaction."""

import json
import uuid

from devpilot_engine.serialization import encode, utc


def append_event(cursor, row, name, payload, validator):
    row["sequence"] += 1
    command = json.loads(row["command_json"])
    event = {
        key: command[key]
        for key in (
            "schema_version",
            "trace_id",
            "tenant_id",
            "project_id",
            "task_id",
            "execution_id",
            "attempt_no",
            "generation",
        )
    }
    event.update(
        message_id="event-" + str(uuid.uuid4()),
        message_type=f"execution.{name}.v1",
        occurred_at=utc(),
        lease_epoch=row["lease_epoch"],
        sequence=row["sequence"],
        payload=payload,
    )
    wire = encode(event)
    validator.validate("execution-event", wire)
    cursor.execute(
        "INSERT INTO engine_event(message_id,execution_id,sequence,wire) VALUES (%s,%s,%s,%s)",
        (event["message_id"], row["execution_id"], row["sequence"], wire),
    )
    cursor.execute(
        "UPDATE execution_job SET sequence=%s WHERE execution_id=%s",
        (row["sequence"], row["execution_id"]),
    )
