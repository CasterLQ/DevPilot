"""W3C TraceContext + OpenInference LLM tracing with OTLP/HTTP JSON, JSONL, and in-memory export.

Produces standards-compliant OTLP/HTTP JSON ExportTraceServiceRequest payloads compatible with
Arize Phoenix, Langfuse, and OpenTelemetry Collector without requiring extra runtime packages.
"""

from __future__ import annotations

import base64
import contextvars
import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Sequence

import httpx

_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|Bearer\s+[A-Za-z0-9._-]{16,})"
)
_MAX_ATTR_LEN = 512

_ACTIVE_SPAN_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "devpilot_active_span_id", default=None
)


def sanitize_trace_value(value: Any) -> Any:
    """Redact potential credentials and bound string lengths before attaching span attributes."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = str(value)
    text = _SECRET_PATTERN.sub("[REDACTED_SECRET]", text)
    if len(text) > _MAX_ATTR_LEN:
        return text[: _MAX_ATTR_LEN - 3] + "..."
    return text


@dataclass
class SpanRecord:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    openinference_kind: str
    start_time_ns: int
    end_time_ns: int = 0
    status: str = "OK"
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> float:
        end = self.end_time_ns or self.start_time_ns
        return round(max(0.0, (end - self.start_time_ns) / 1_000_000.0), 3)

    def set_attribute(self, key: str, value: Any) -> None:
        if value is not None:
            self.attributes[str(key)] = sanitize_trace_value(value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "name": self.name,
            "openinference_kind": self.openinference_kind,
            "status": self.status,
            "start_time_ns": self.start_time_ns,
            "end_time_ns": self.end_time_ns,
            "duration_ms": self.duration_ms,
            "attributes": dict(self.attributes),
        }


def _otlp_attr_value(value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    return {"stringValue": sanitize_trace_value(value)}


def build_otlp_payload(spans: Sequence[SpanRecord], service_name: str) -> dict[str, Any]:
    """Encode SpanRecords as a standards-compliant OTLP/HTTP JSON ExportTraceServiceRequest."""
    otlp_spans = []
    for span in spans:
        rec = span.to_dict()
        otlp_spans.append(
            {
                "traceId": rec["trace_id"],
                "spanId": rec["span_id"],
                **({"parentSpanId": rec["parent_span_id"]} if rec["parent_span_id"] else {}),
                "name": rec["name"],
                "kind": 1,
                "startTimeUnixNano": str(rec["start_time_ns"]),
                "endTimeUnixNano": str(rec["end_time_ns"]),
                "attributes": [
                    {"key": k, "value": _otlp_attr_value(v)}
                    for k, v in rec["attributes"].items()
                ],
                "status": {"code": 2 if rec["status"] == "ERROR" else 1},
            }
        )
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service_name}},
                        {"key": "service.version", "value": {"stringValue": "0.1.0"}},
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "devpilot.agent_engine", "version": "0.1.0"},
                        "spans": otlp_spans,
                    }
                ],
            }
        ]
    }


class JsonlSpanExporter:
    """Appends redacted OpenInference span records to a JSONL file."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def export(self, spans: Sequence[SpanRecord]) -> bool:
        if not spans:
            return True
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                for span in spans:
                    handle.write(json.dumps(span.to_dict(), ensure_ascii=False) + "\n")
            return True
        except OSError:
            return False


class OtlpHttpJsonSpanExporter:
    """Best-effort OTLP/HTTP JSON exporter compatible with Arize Phoenix, Langfuse, and OTel Collector."""

    def __init__(
        self,
        endpoint: str,
        *,
        headers: dict[str, str] | None = None,
        service_name: str = "devpilot-agent-engine",
        timeout_seconds: float = 3.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._endpoint = endpoint
        self._headers = {"Content-Type": "application/json", **(headers or {})}
        self._service_name = service_name
        self._timeout = timeout_seconds
        self._transport = transport

    def export(self, spans: Sequence[SpanRecord]) -> bool:
        if not spans:
            return True
        payload = build_otlp_payload(spans, self._service_name)
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.post(self._endpoint, json=payload, headers=self._headers)
                return 200 <= resp.status_code < 300
        except Exception:
            return False


def _resolve_otlp_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    raw = os.getenv("DEVPILOT_OTLP_HEADERS", "").strip()
    if raw:
        for pair in raw.split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                if k.strip():
                    headers[k.strip()] = v.strip()
    lf_pub = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    lf_sec = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    if lf_pub and lf_sec and "Authorization" not in headers:
        token = base64.b64encode(f"{lf_pub}:{lf_sec}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"
    return headers


class ExecutionTracer:
    """Scoped W3C + OpenInference tracer bound to one workflow execution."""

    def __init__(
        self,
        *,
        trace_id: str,
        tenant_id: str,
        project_id: str,
        task_id: str,
        execution_id: str,
        exporter_mode: str | None = None,
        otlp_endpoint: str | None = None,
        jsonl_path: str | Path | None = None,
        transport: httpx.BaseTransport | None = None,
        max_spans: int = 200,
    ) -> None:
        self.app_trace_id = trace_id
        self.otel_trace_id = secrets.token_hex(16)
        self.base_attrs = {
            "devpilot.trace_id": sanitize_trace_value(trace_id),
            "devpilot.tenant_id": sanitize_trace_value(tenant_id),
            "devpilot.project_id": sanitize_trace_value(project_id),
            "devpilot.task_id": sanitize_trace_value(task_id),
            "devpilot.execution_id": sanitize_trace_value(execution_id),
        }
        mode = (exporter_mode or os.getenv("DEVPILOT_OTEL_EXPORTER", "")).strip().lower()
        endpoint = (otlp_endpoint or os.getenv("DEVPILOT_OTLP_ENDPOINT", "")).strip()
        if not mode:
            mode = "otlp_http" if endpoint else "memory"
        self.exporter_mode = mode
        self._max_spans = max(1, int(max_spans))
        self._spans: list[SpanRecord] = []
        self._flushed_count = 0
        self._otlp_exporter: OtlpHttpJsonSpanExporter | None = None
        self._jsonl_exporter: JsonlSpanExporter | None = None

        if mode == "otlp_http" and endpoint:
            self._otlp_exporter = OtlpHttpJsonSpanExporter(
                endpoint,
                headers=_resolve_otlp_headers(),
                transport=transport,
            )
        elif mode == "jsonl":
            target = jsonl_path or os.getenv("DEVPILOT_TRACE_JSONL_PATH", "/tmp/devpilot_traces.jsonl")
            self._jsonl_exporter = JsonlSpanExporter(target)

    @property
    def records(self) -> list[dict[str, Any]]:
        return [s.to_dict() for s in self._spans]

    @contextmanager
    def span(
        self,
        name: str,
        *,
        kind: str = "CHAIN",
        attributes: dict[str, Any] | None = None,
    ) -> Iterator[SpanRecord]:
        parent_id = _ACTIVE_SPAN_ID.get()
        span_id = secrets.token_hex(8)
        merged = {**self.base_attrs, "openinference.span.kind": kind}
        if attributes:
            for k, v in attributes.items():
                if v is not None:
                    merged[str(k)] = sanitize_trace_value(v)
        record = SpanRecord(
            trace_id=self.otel_trace_id,
            span_id=span_id,
            parent_span_id=parent_id,
            name=name,
            openinference_kind=kind,
            start_time_ns=time.time_ns(),
            attributes=merged,
        )
        token = _ACTIVE_SPAN_ID.set(span_id)
        try:
            yield record
        except Exception as error:
            record.status = "ERROR"
            record.set_attribute("error.type", type(error).__name__)
            raise
        finally:
            record.end_time_ns = time.time_ns()
            _ACTIVE_SPAN_ID.reset(token)
            if len(self._spans) < self._max_spans:
                self._spans.append(record)

    def flush(self) -> None:
        pending = self._spans[self._flushed_count :]
        if not pending:
            return
        if self._otlp_exporter is not None:
            self._otlp_exporter.export(pending)
        if self._jsonl_exporter is not None:
            self._jsonl_exporter.export(pending)
        self._flushed_count = len(self._spans)

    def close(self) -> None:
        self.flush()

    def summary(self) -> dict[str, Any]:
        """Return a compact, report-safe OpenTelemetry trace summary."""
        self.flush()
        records = [s.to_dict() for s in self._spans]
        kinds: dict[str, int] = {}
        total_ms = 0.0
        for rec in records:
            kind = str(rec.get("openinference_kind", "INTERNAL"))
            kinds[kind] = kinds.get(kind, 0) + 1
            if rec.get("parent_span_id") is None:
                total_ms = max(total_ms, float(rec.get("duration_ms", 0.0)))
        if total_ms == 0.0 and records:
            total_ms = round(sum(float(r.get("duration_ms", 0.0)) for r in records), 3)
        return {
            "app_trace_id": self.app_trace_id,
            "otel_trace_id": self.otel_trace_id,
            "exporter": self.exporter_mode,
            "span_count": len(records),
            "span_kinds": kinds,
            "total_duration_ms": round(total_ms, 3),
            "spans": [
                {
                    "name": rec["name"],
                    "kind": rec["openinference_kind"],
                    "status": rec["status"],
                    "duration_ms": rec["duration_ms"],
                }
                for rec in records[:64]
            ],
        }
