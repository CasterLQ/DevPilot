import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

BASE = "https://contracts.devpilot.invalid/v1/"
KINDS = {
    "analysis-requested",
    "cancel-requested",
    "execution-event",
    "task-request",
    "task-receipt",
    "task-view",
    "task-event",
}
BINDING_FIELDS = {
    "tenant_id",
    "project_id",
    "task_id",
    "execution_id",
    "attempt_no",
    "generation",
}


class ContractError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _utc(value):
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:[0-5]\d(?:\.\d{1,6})?Z", value):
            return False
        datetime.fromisoformat(value)
        return True
    except (ValueError, TypeError):
        return False


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("INVALID_JSON")
        result[key] = value
    return result


def _no_float(_):
    raise ContractError("INVALID_JSON")


def _integer(token):
    if len(token.lstrip("-")) > 1000:
        raise ContractError("INVALID_JSON")
    return int(token)


def _check_strings(value):
    if isinstance(value, str):
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ContractError("INVALID_JSON")
    elif isinstance(value, dict):
        for key, child in value.items():
            _check_strings(key)
            _check_strings(child)
    elif isinstance(value, list):
        for child in value:
            _check_strings(child)


def _check_depth(raw):
    depth = 0
    quoted = escaped = False
    for byte in raw:
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte in (91, 123):
            depth += 1
            if depth > 32:
                raise ContractError("INVALID_JSON")
        elif byte in (93, 125):
            depth -= 1


class ContractValidator:
    def __init__(self, schema_dir):
        schemas = {
            file.stem.removesuffix(".schema"): json.loads(file.read_text(encoding="utf-8"))
            for file in Path(schema_dir).glob("*.schema.json")
        }
        if not (KINDS | {"envelope"}).issubset(schemas):
            raise ValueError("Contract bundle incomplete")
        if any(
            schemas[name].get("$id") != BASE + name + ".schema.json"
            for name in KINDS | {"envelope"}
        ):
            raise ValueError("Contract bundle identifiers do not match")
        registry = Registry().with_resources(
            (value["$id"], Resource.from_contents(value)) for value in schemas.values()
        )
        checker = FormatChecker()
        checker.checks("date-time")(_utc)
        self.validators = {
            name: Draft202012Validator(schema, registry=registry, format_checker=checker)
            for name, schema in schemas.items()
        }

    def validate(self, kind, raw, binding=None):
        if kind not in KINDS:
            raise ContractError("SCHEMA_INVALID")
        limit = 65536 if kind == "execution-event" else 262144
        if len(raw) > limit:
            raise ContractError("TOO_LARGE")
        try:
            if raw.startswith(b"\xef\xbb\xbf"):
                raise ContractError("INVALID_JSON")
            _check_depth(raw)
            value = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_pairs,
                parse_constant=_no_float,
                parse_float=_no_float,
                parse_int=_integer,
            )
            _check_strings(value)
        except (ValueError, UnicodeError, RecursionError):
            raise ContractError("INVALID_JSON") from None
        if next(self.validators[kind].iter_errors(value), None) is not None:
            raise ContractError("SCHEMA_INVALID")
        if binding is not None:
            if not isinstance(binding, dict) or set(binding) != BINDING_FIELDS:
                raise ContractError("SCOPE_MISMATCH")
            if any(
                type(expected) is not type(value.get(key)) or value.get(key) != expected
                for key, expected in binding.items()
            ):
                raise ContractError("SCOPE_MISMATCH")
        self._semantics(value)
        return value

    @staticmethod
    def _semantics(value):
        payload = value.get("payload", {})
        kind = value.get("message_type")
        expiry = (
            "deadline_at"
            if kind == "analysis.requested.v1"
            else "lease_expires_at"
            if kind == "execution.heartbeat.v1"
            else None
        )
        if expiry and datetime.fromisoformat(payload[expiry]) <= datetime.fromisoformat(
            value["occurred_at"]
        ):
            raise ContractError("SEMANTIC_INVALID")
        if kind == "execution.usage_reported.v1" and payload["usage_status"] == "reported":
            if payload["input_tokens"] + payload["output_tokens"] != payload["total_tokens"]:
                raise ContractError("SEMANTIC_INVALID")

    def request_fingerprint(self, raw):
        value = self.validate("task-request", raw)
        normalized = {
            "message": value["message"],
            "project_id": value["project_id"],
            "session_id": value.get("session_id"),
        }
        canonical = json.dumps(
            normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
