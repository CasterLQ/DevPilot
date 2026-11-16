import json
import uuid

from devpilot_engine.storage.database import database


class CallBudgetExceeded(RuntimeError):
    pass


def provider_usage(response):
    def field(value, key):
        return value.get(key) if isinstance(value, dict) else getattr(value, key, None)

    usage = field(response, "response_usage")
    if usage is None:
        usage = field(response, "usage")
    input_tokens = field(usage, "input_tokens")
    output_tokens = field(usage, "output_tokens")
    if input_tokens is None:
        input_tokens = field(usage, "prompt_tokens")
    if output_tokens is None:
        output_tokens = field(usage, "completion_tokens")
    input_tokens = input_tokens if type(input_tokens) is int and input_tokens >= 0 else None
    output_tokens = output_tokens if type(output_tokens) is int and output_tokens >= 0 else None
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens
        if input_tokens is not None and output_tokens is not None
        else None,
    }


class ExecutionGuard:
    def __init__(self, command, lease, repository, authorize, *, provider, max_calls):
        self.command, self.lease, self.repository, self.authorize = (
            command,
            lease,
            repository,
            authorize,
        )
        self.provider, self.max_calls = provider, max_calls
        self.knowledge = None

    def check(self):
        self.repository.check_lease(self.lease)
        self.authorize(self.command)
        if self.knowledge:
            self.knowledge.validate_current()

    def require_scope(self, scope):
        if (scope.tenant_id, scope.user_id, scope.project_id) != (
            self.command["tenant_id"],
            self.command["payload"]["requested_by"],
            self.command["project_id"],
        ):
            raise ValueError("MEMORY_SCOPE_MISMATCH")

    def admit(self, role):
        self.check()
        call_id = "call-" + str(uuid.uuid4())
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT execution_id FROM execution_job WHERE execution_id=%s AND state='RUNNING'
                AND worker_id=%s AND lease_epoch=%s AND lease_until>CURRENT_TIMESTAMP(6) FOR UPDATE""",
                (self.lease["execution_id"], self.lease["worker_id"], self.lease["lease_epoch"]),
            )
            if cursor.fetchone() is None:
                raise ValueError("STALE_EXECUTION_LEASE")
            cursor.execute(
                "SELECT COUNT(*) AS used FROM m3_model_call WHERE execution_id=%s",
                (self.lease["execution_id"],),
            )
            if cursor.fetchone()["used"] >= self.max_calls:
                raise CallBudgetExceeded("MODEL_CALL_LIMIT")
            cursor.execute(
                "INSERT INTO m3_model_call(call_id,execution_id,role,provider) VALUES (%s,%s,%s,%s)",
                (call_id, self.lease["execution_id"], role, self.provider),
            )
            from devpilot_engine.serialization import encode

            reservation = {
                "schema_version": "1.0",
                "call_id": call_id,
                "command": self.command,
                "worker_id": self.lease["worker_id"],
                "lease_epoch": self.lease["lease_epoch"],
                "role": role,
                "provider": self.provider,
            }
            cursor.execute(
                "INSERT INTO m6_quota_call(call_id,execution_id,worker_id,lease_epoch,request_json) VALUES (%s,%s,%s,%s,%s)",
                (
                    call_id,
                    self.lease["execution_id"],
                    self.lease["worker_id"],
                    self.lease["lease_epoch"],
                    encode(reservation).decode(),
                ),
            )
            connection.commit()
        from devpilot_engine.runtime import quota

        quota.reserve(call_id)
        self.check()
        return call_id

    def record(self, role, call_id, response, error=None):
        measured = provider_usage(response)
        available = measured["total_tokens"] is not None
        from devpilot_engine.runtime import quota

        # Store settlement first, independently of a potentially expired execution lease.
        quota.record(call_id, self.lease, measured)
        with database() as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE m3_model_call SET status=%s,usage_json=%s WHERE call_id=%s AND execution_id=%s",
                (
                    "ERROR" if error else "RETURNED",
                    json.dumps(measured),
                    call_id,
                    self.lease["execution_id"],
                ),
            )
            connection.commit()
        if self.provider != "mock":
            try:
                self.repository.emit(
                    self.lease,
                    "usage_reported",
                    {
                        "usage_id": call_id,
                        "usage_scope": "provider_request",
                        "stage": role,
                        "model_id": self.provider,
                        "usage_status": "reported" if available else "unavailable",
                        **measured,
                    },
                )
            except ValueError:
                pass  # Usage remains durable even when the lease has already been lost.
