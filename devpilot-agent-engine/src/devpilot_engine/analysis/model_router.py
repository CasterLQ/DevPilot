"""Multi-model tiered routing, sliding-window circuit breaker, backoff retry, fallback, and cost telemetry."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Callable, Literal

import httpx

from devpilot_engine.analysis.config import Settings
from devpilot_engine.analysis.context.model_guard import ContextBudgetExceeded

FAST_TIER_ROLES = frozenset(
    {"Planner", "MemoryCapture", "MemorySearch", "ContextSummary", "ToolCompression"}
)
REASONING_TIER_ROLES = frozenset({"Research", "Developer", "Reviewer", "EvidenceVerifier"})

TRANSIENT_HTTP_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504})
NON_RETRYABLE_HTTP_STATUSES = frozenset({400, 401, 403, 404, 422})
TRANSIENT_ERROR_NAMES = frozenset(
    {
        "RateLimitError",
        "APITimeoutError",
        "APIConnectionError",
        "InternalServerError",
        "ServiceUnavailableError",
        "TimeoutError",
        "ReadTimeout",
        "ConnectTimeout",
    }
)

# Indicative USD per 1M tokens (input, output) for cost attribution telemetry.
_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.14, 0.28),
    "deepseek-flash": (0.14, 0.28),
    "deepseek-reasoner": (0.55, 2.19),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}
_DEFAULT_TIER_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "fast": (0.15, 0.60),
    "reasoning": (0.55, 2.19),
    "fallback": (0.20, 0.80),
}


class CircuitOpenError(RuntimeError):
    """Raised when a model endpoint's circuit breaker is OPEN and no fallback is available."""


@dataclass
class _BreakerBucket:
    state: Literal["closed", "open", "half_open"] = "closed"
    failures: deque[float] = field(default_factory=deque)
    opened_at: float = 0.0
    half_open_in_flight: bool = False


class ModelCircuitBreaker:
    """Thread-safe sliding-window circuit breaker per (provider, model_id) endpoint."""

    def __init__(
        self,
        *,
        failure_threshold: int | None = None,
        window_seconds: float | None = None,
        recovery_timeout_seconds: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = max(
            1, int(failure_threshold or os.getenv("MODEL_CB_FAILURE_THRESHOLD", "5"))
        )
        self.window_seconds = max(
            1.0, float(window_seconds or os.getenv("MODEL_CB_WINDOW_SECONDS", "60"))
        )
        self.recovery_timeout_seconds = max(
            0.1, float(recovery_timeout_seconds or os.getenv("MODEL_CB_RECOVERY_SECONDS", "60"))
        )
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], _BreakerBucket] = {}

    def _bucket(self, key: tuple[str, str]) -> _BreakerBucket:
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = _BreakerBucket()
            self._buckets[key] = bucket
        return bucket

    def state_of(self, provider: str, model_id: str) -> str:
        with self._lock:
            bucket = self._buckets.get((provider, model_id))
            if bucket is None:
                return "closed"
            if (
                bucket.state == "open"
                and (self._clock() - bucket.opened_at) >= self.recovery_timeout_seconds
            ):
                return "half_open"
            return bucket.state

    def allow_request(self, provider: str, model_id: str) -> bool:
        now = self._clock()
        with self._lock:
            bucket = self._bucket((provider, model_id))
            if bucket.state == "closed":
                return True
            if bucket.state == "open":
                if (now - bucket.opened_at) >= self.recovery_timeout_seconds:
                    bucket.state = "half_open"
                    bucket.half_open_in_flight = True
                    return True
                return False
            # half_open: allow only one probe call at a time to prevent thundering herd.
            if not bucket.half_open_in_flight:
                bucket.half_open_in_flight = True
                return True
            return False

    def record_success(self, provider: str, model_id: str) -> None:
        with self._lock:
            bucket = self._bucket((provider, model_id))
            bucket.state = "closed"
            bucket.failures.clear()
            bucket.opened_at = 0.0
            bucket.half_open_in_flight = False

    def record_transient_failure(self, provider: str, model_id: str) -> str:
        now = self._clock()
        with self._lock:
            bucket = self._bucket((provider, model_id))
            if bucket.state == "half_open":
                bucket.state = "open"
                bucket.opened_at = now
                bucket.half_open_in_flight = False
                return bucket.state
            cutoff = now - self.window_seconds
            while bucket.failures and bucket.failures[0] < cutoff:
                bucket.failures.popleft()
            bucket.failures.append(now)
            if len(bucket.failures) >= self.failure_threshold:
                bucket.state = "open"
                bucket.opened_at = now
            return bucket.state

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


DEFAULT_CIRCUIT_BREAKER = ModelCircuitBreaker()


def estimate_call_cost_usd(
    provider: str,
    model_id: str,
    tier: str,
    input_tokens: int | None,
    output_tokens: int | None,
) -> float:
    """Estimate call cost in USD from token counts and indicative tiered model rates."""
    if provider == "mock" or model_id.startswith("devpilot-offline-mock"):
        return 0.0
    in_tok = max(0, int(input_tokens or 0))
    out_tok = max(0, int(output_tokens or 0))
    if in_tok == 0 and out_tok == 0:
        return 0.0
    in_rate, out_rate = _MODEL_PRICING_PER_1M.get(
        model_id.lower(),
        _DEFAULT_TIER_PRICING_PER_1M.get(tier, (0.55, 2.19)),
    )
    return round((in_tok * in_rate + out_tok * out_rate) / 1_000_000.0, 6)


def _extract_tokens(response: Any) -> tuple[int | None, int | None]:
    if response is None:
        return None, None
    usage = getattr(response, "response_usage", None)
    if usage is None:
        usage = getattr(response, "usage", None)
    if usage is None:
        return None, None

    def pick(key: str) -> int | None:
        val = usage.get(key) if isinstance(usage, dict) else getattr(usage, key, None)
        return val if type(val) is int and val >= 0 else None

    in_tok = pick("input_tokens")
    if in_tok is None:
        in_tok = pick("prompt_tokens")
    out_tok = pick("output_tokens")
    if out_tok is None:
        out_tok = pick("completion_tokens")
    return in_tok, out_tok


@dataclass(frozen=True)
class ModelEndpoint:
    provider: Literal["mock", "deepseek", "openai"]
    model_id: str
    base_url: str
    api_key: str
    tier: Literal["fast", "reasoning", "fallback"]


@dataclass(frozen=True)
class ModelRouteDecision:
    role: str
    tier: Literal["fast", "reasoning"]
    primary: ModelEndpoint
    fallback: ModelEndpoint | None = None


def resolve_route(settings: Settings, role: str) -> ModelRouteDecision:
    """Resolve role-based tier (fast vs reasoning) and optional fallback model."""
    tier: Literal["fast", "reasoning"] = "fast" if role in FAST_TIER_ROLES else "reasoning"

    primary_provider = settings.model_provider
    primary_id = settings.model_id
    primary_base_url = settings.model_base_url
    primary_api_key = settings.model_api_key.get_secret_value()

    if tier == "fast" and (settings.fast_model_id or settings.fast_model_provider):
        primary_provider = settings.fast_model_provider or settings.model_provider
        primary_id = settings.fast_model_id or settings.model_id
        primary_base_url = settings.fast_model_base_url or settings.model_base_url
        primary_api_key = (
            settings.fast_model_api_key.get_secret_value()
            or settings.model_api_key.get_secret_value()
        )
    elif primary_provider == "mock":
        primary_id = f"devpilot-offline-mock-{tier}"

    primary = ModelEndpoint(
        provider=primary_provider,
        model_id=primary_id,
        base_url=primary_base_url,
        api_key=primary_api_key,
        tier=tier,
    )

    fallback: ModelEndpoint | None = None
    if settings.fallback_model_id or settings.fallback_model_provider:
        fb_provider = settings.fallback_model_provider or settings.model_provider
        fb_id = settings.fallback_model_id or settings.model_id
        if (fb_provider, fb_id) != (primary.provider, primary.model_id):
            fallback = ModelEndpoint(
                provider=fb_provider,
                model_id=fb_id,
                base_url=settings.fallback_model_base_url or settings.model_base_url,
                api_key=(
                    settings.fallback_model_api_key.get_secret_value()
                    or settings.model_api_key.get_secret_value()
                ),
                tier="fallback",
            )

    return ModelRouteDecision(role=role, tier=tier, primary=primary, fallback=fallback)


def _error_status_code(error: BaseException) -> int | None:
    status = getattr(error, "status_code", None)
    if isinstance(status, int):
        return status
    response = getattr(error, "response", None)
    resp_status = getattr(response, "status_code", None)
    if isinstance(resp_status, int):
        return resp_status
    return None


def is_transient_error(error: BaseException) -> bool:
    """Return True only for rate-limit, timeout, network, or 5xx transient provider errors."""
    if isinstance(
        error,
        (ContextBudgetExceeded, CircuitOpenError, ValueError, PermissionError, KeyError, TypeError),
    ):
        return False
    if type(error).__name__ in {"CallBudgetExceeded", "AuthenticationError", "BadRequestError"}:
        return False
    status = _error_status_code(error)
    if status is not None:
        if status in NON_RETRYABLE_HTTP_STATUSES:
            return False
        if status in TRANSIENT_HTTP_STATUSES:
            return True
    if isinstance(
        error,
        (
            TimeoutError,
            asyncio.TimeoutError,
            ConnectionError,
            httpx.TimeoutException,
            httpx.NetworkError,
        ),
    ):
        return True
    return type(error).__name__ in TRANSIENT_ERROR_NAMES


def extract_retry_after_seconds(error: BaseException) -> float | None:
    """Parse numeric Retry-After header from an HTTP/SDK exception if present."""
    headers = getattr(error, "headers", None)
    if headers is None:
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", None)
    if not headers or not hasattr(headers, "get"):
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    if raw is None:
        return None
    try:
        value = float(str(raw).strip())
        return value if value >= 0 else None
    except ValueError:
        return None


def compute_backoff_seconds(
    attempt: int,
    base_seconds: float,
    max_seconds: float,
    retry_after: float | None = None,
) -> float:
    """Bounded exponential backoff honoring Retry-After when available."""
    if retry_after is not None:
        return min(max_seconds, max(0.0, retry_after))
    return min(max_seconds, max(0.0, base_seconds * (2**attempt)))


class ResilientRoutingMixin:
    """Adds sliding-window circuit breaker, transient backoff retry, fallback failover, and cost/TTFT telemetry."""

    route_role: str = "Planner"
    route_tier: str = "reasoning"
    route_max_retries: int = 2
    route_retry_base_seconds: float = 0.5
    route_retry_max_seconds: float = 8.0
    fallback_model_factory: Callable[[], Any] | None = None
    circuit_breaker: ModelCircuitBreaker | None = None
    routing_events: list[dict[str, Any]]
    _sleep_sync: Callable[[float], None] = staticmethod(time.sleep)
    _sleep_async: Callable[[float], Any] = staticmethod(asyncio.sleep)

    def _record_route_event(
        self,
        *,
        selected_model_id: str,
        selected_provider: str,
        tier: str,
        retries: int,
        fallback_used: bool,
        ttft_ms: float,
        total_ms: float,
        status: str,
        response: Any = None,
        circuit_short_circuited: bool = False,
        error_type: str | None = None,
    ) -> None:
        if not hasattr(self, "routing_events") or self.routing_events is None:
            self.routing_events = []
        in_tok, out_tok = _extract_tokens(response)
        entry: dict[str, Any] = {
            "role": getattr(self, "route_role", getattr(self, "role_name", "unknown")),
            "tier": tier,
            "model_id": selected_model_id,
            "provider": selected_provider,
            "retries": retries,
            "fallback_used": fallback_used,
            "circuit_short_circuited": circuit_short_circuited,
            "ttft_ms": round(max(0.0, ttft_ms), 2),
            "total_ms": round(max(0.0, total_ms), 2),
            "estimated_cost_usd": estimate_call_cost_usd(
                selected_provider, selected_model_id, tier, in_tok, out_tok
            ),
            "status": status,
        }
        if error_type:
            entry["error_type"] = error_type
        self.routing_events.append(entry)

    def _build_fallback(self):
        factory = getattr(self, "fallback_model_factory", None)
        return factory() if callable(factory) else None

    def _breaker(self) -> ModelCircuitBreaker | None:
        return getattr(self, "circuit_breaker", None)

    def invoke(self, messages, **kwargs):
        started = perf_counter()
        retries = 0
        max_retries = max(0, int(getattr(self, "route_max_retries", 2)))
        base_s = float(getattr(self, "route_retry_base_seconds", 0.5))
        max_s = float(getattr(self, "route_retry_max_seconds", 8.0))
        provider_name = str(getattr(self, "provider", "unknown"))
        model_id = str(getattr(self, "id", "unknown"))
        tier = str(getattr(self, "route_tier", "reasoning"))
        breaker = self._breaker()

        if breaker is not None and not breaker.allow_request(provider_name, model_id):
            fallback = self._build_fallback()
            if fallback is not None:
                fb_started = perf_counter()
                response = fallback.invoke(messages, **kwargs)
                total_ms = (perf_counter() - started) * 1000.0
                fb_ms = (perf_counter() - fb_started) * 1000.0
                self._record_route_event(
                    selected_model_id=str(getattr(fallback, "id", "fallback")),
                    selected_provider=str(getattr(fallback, "provider", "fallback")),
                    tier="fallback",
                    retries=0,
                    fallback_used=True,
                    circuit_short_circuited=True,
                    ttft_ms=fb_ms,
                    total_ms=total_ms,
                    status="ok",
                    response=response,
                )
                return response
            elapsed_ms = (perf_counter() - started) * 1000.0
            self._record_route_event(
                selected_model_id=model_id,
                selected_provider=provider_name,
                tier=tier,
                retries=0,
                fallback_used=False,
                circuit_short_circuited=True,
                ttft_ms=elapsed_ms,
                total_ms=elapsed_ms,
                status="failed",
                error_type="CircuitOpenError",
            )
            raise CircuitOpenError(f"Circuit open for {provider_name}:{model_id}")

        while True:
            try:
                response = super().invoke(messages, **kwargs)
                if breaker is not None:
                    breaker.record_success(provider_name, model_id)
                elapsed_ms = (perf_counter() - started) * 1000.0
                self._record_route_event(
                    selected_model_id=model_id,
                    selected_provider=provider_name,
                    tier=tier,
                    retries=retries,
                    fallback_used=False,
                    ttft_ms=elapsed_ms,
                    total_ms=elapsed_ms,
                    status="ok",
                    response=response,
                )
                return response
            except Exception as error:
                if not is_transient_error(error):
                    elapsed_ms = (perf_counter() - started) * 1000.0
                    self._record_route_event(
                        selected_model_id=model_id,
                        selected_provider=provider_name,
                        tier=tier,
                        retries=retries,
                        fallback_used=False,
                        ttft_ms=elapsed_ms,
                        total_ms=elapsed_ms,
                        status="failed",
                        error_type=type(error).__name__,
                    )
                    raise
                if breaker is not None:
                    breaker.record_transient_failure(provider_name, model_id)
                if retries < max_retries and (
                    breaker is None or breaker.state_of(provider_name, model_id) != "open"
                ):
                    delay = compute_backoff_seconds(
                        retries, base_s, max_s, extract_retry_after_seconds(error)
                    )
                    retries += 1
                    if delay > 0:
                        self._sleep_sync(delay)
                    continue
                fallback = self._build_fallback()
                if fallback is not None:
                    fb_started = perf_counter()
                    response = fallback.invoke(messages, **kwargs)
                    total_ms = (perf_counter() - started) * 1000.0
                    fb_ms = (perf_counter() - fb_started) * 1000.0
                    self._record_route_event(
                        selected_model_id=str(getattr(fallback, "id", "fallback")),
                        selected_provider=str(getattr(fallback, "provider", "fallback")),
                        tier="fallback",
                        retries=retries,
                        fallback_used=True,
                        ttft_ms=fb_ms,
                        total_ms=total_ms,
                        status="ok",
                        response=response,
                    )
                    return response
                elapsed_ms = (perf_counter() - started) * 1000.0
                self._record_route_event(
                    selected_model_id=model_id,
                    selected_provider=provider_name,
                    tier=tier,
                    retries=retries,
                    fallback_used=False,
                    ttft_ms=elapsed_ms,
                    total_ms=elapsed_ms,
                    status="failed",
                    error_type=type(error).__name__,
                )
                raise

    async def ainvoke(self, messages, **kwargs):
        started = perf_counter()
        retries = 0
        max_retries = max(0, int(getattr(self, "route_max_retries", 2)))
        base_s = float(getattr(self, "route_retry_base_seconds", 0.5))
        max_s = float(getattr(self, "route_retry_max_seconds", 8.0))
        provider_name = str(getattr(self, "provider", "unknown"))
        model_id = str(getattr(self, "id", "unknown"))
        tier = str(getattr(self, "route_tier", "reasoning"))
        breaker = self._breaker()

        if breaker is not None and not breaker.allow_request(provider_name, model_id):
            fallback = self._build_fallback()
            if fallback is not None:
                fb_started = perf_counter()
                response = await fallback.ainvoke(messages, **kwargs)
                total_ms = (perf_counter() - started) * 1000.0
                fb_ms = (perf_counter() - fb_started) * 1000.0
                self._record_route_event(
                    selected_model_id=str(getattr(fallback, "id", "fallback")),
                    selected_provider=str(getattr(fallback, "provider", "fallback")),
                    tier="fallback",
                    retries=0,
                    fallback_used=True,
                    circuit_short_circuited=True,
                    ttft_ms=fb_ms,
                    total_ms=total_ms,
                    status="ok",
                    response=response,
                )
                return response
            elapsed_ms = (perf_counter() - started) * 1000.0
            self._record_route_event(
                selected_model_id=model_id,
                selected_provider=provider_name,
                tier=tier,
                retries=0,
                fallback_used=False,
                circuit_short_circuited=True,
                ttft_ms=elapsed_ms,
                total_ms=elapsed_ms,
                status="failed",
                error_type="CircuitOpenError",
            )
            raise CircuitOpenError(f"Circuit open for {provider_name}:{model_id}")

        while True:
            try:
                response = await super().ainvoke(messages, **kwargs)
                if breaker is not None:
                    breaker.record_success(provider_name, model_id)
                elapsed_ms = (perf_counter() - started) * 1000.0
                self._record_route_event(
                    selected_model_id=model_id,
                    selected_provider=provider_name,
                    tier=tier,
                    retries=retries,
                    fallback_used=False,
                    ttft_ms=elapsed_ms,
                    total_ms=elapsed_ms,
                    status="ok",
                    response=response,
                )
                return response
            except Exception as error:
                if not is_transient_error(error):
                    elapsed_ms = (perf_counter() - started) * 1000.0
                    self._record_route_event(
                        selected_model_id=model_id,
                        selected_provider=provider_name,
                        tier=tier,
                        retries=retries,
                        fallback_used=False,
                        ttft_ms=elapsed_ms,
                        total_ms=elapsed_ms,
                        status="failed",
                        error_type=type(error).__name__,
                    )
                    raise
                if breaker is not None:
                    breaker.record_transient_failure(provider_name, model_id)
                if retries < max_retries and (
                    breaker is None or breaker.state_of(provider_name, model_id) != "open"
                ):
                    delay = compute_backoff_seconds(
                        retries, base_s, max_s, extract_retry_after_seconds(error)
                    )
                    retries += 1
                    if delay > 0:
                        await self._sleep_async(delay)
                    continue
                fallback = self._build_fallback()
                if fallback is not None:
                    fb_started = perf_counter()
                    response = await fallback.ainvoke(messages, **kwargs)
                    total_ms = (perf_counter() - started) * 1000.0
                    fb_ms = (perf_counter() - fb_started) * 1000.0
                    self._record_route_event(
                        selected_model_id=str(getattr(fallback, "id", "fallback")),
                        selected_provider=str(getattr(fallback, "provider", "fallback")),
                        tier="fallback",
                        retries=retries,
                        fallback_used=True,
                        ttft_ms=fb_ms,
                        total_ms=total_ms,
                        status="ok",
                        response=response,
                    )
                    return response
                elapsed_ms = (perf_counter() - started) * 1000.0
                self._record_route_event(
                    selected_model_id=model_id,
                    selected_provider=provider_name,
                    tier=tier,
                    retries=retries,
                    fallback_used=False,
                    ttft_ms=elapsed_ms,
                    total_ms=elapsed_ms,
                    status="failed",
                    error_type=type(error).__name__,
                )
                raise

    async def ainvoke_stream(self, messages, **kwargs):
        started = perf_counter()
        retries = 0
        max_retries = max(0, int(getattr(self, "route_max_retries", 2)))
        base_s = float(getattr(self, "route_retry_base_seconds", 0.5))
        max_s = float(getattr(self, "route_retry_max_seconds", 8.0))
        provider_name = str(getattr(self, "provider", "unknown"))
        model_id = str(getattr(self, "id", "unknown"))
        tier = str(getattr(self, "route_tier", "reasoning"))
        breaker = self._breaker()

        if breaker is not None and not breaker.allow_request(provider_name, model_id):
            fallback = self._build_fallback()
            if fallback is not None:
                fb_started = perf_counter()
                fb_ttft_ms: float | None = None
                last_chunk = None
                async for chunk in fallback.ainvoke_stream(messages, **kwargs):
                    if fb_ttft_ms is None:
                        fb_ttft_ms = (perf_counter() - fb_started) * 1000.0
                    last_chunk = chunk
                    yield chunk
                total_ms = (perf_counter() - started) * 1000.0
                self._record_route_event(
                    selected_model_id=str(getattr(fallback, "id", "fallback")),
                    selected_provider=str(getattr(fallback, "provider", "fallback")),
                    tier="fallback",
                    retries=0,
                    fallback_used=True,
                    circuit_short_circuited=True,
                    ttft_ms=(
                        fb_ttft_ms
                        if fb_ttft_ms is not None
                        else (perf_counter() - fb_started) * 1000.0
                    ),
                    total_ms=total_ms,
                    status="ok",
                    response=last_chunk,
                )
                return
            elapsed_ms = (perf_counter() - started) * 1000.0
            self._record_route_event(
                selected_model_id=model_id,
                selected_provider=provider_name,
                tier=tier,
                retries=0,
                fallback_used=False,
                circuit_short_circuited=True,
                ttft_ms=elapsed_ms,
                total_ms=elapsed_ms,
                status="failed",
                error_type="CircuitOpenError",
            )
            raise CircuitOpenError(f"Circuit open for {provider_name}:{model_id}")

        while True:
            ttft_ms: float | None = None
            yielded_any = False
            last_chunk = None
            try:
                async for chunk in super().ainvoke_stream(messages, **kwargs):
                    if ttft_ms is None:
                        ttft_ms = (perf_counter() - started) * 1000.0
                    yielded_any = True
                    last_chunk = chunk
                    yield chunk
                if breaker is not None:
                    breaker.record_success(provider_name, model_id)
                total_ms = (perf_counter() - started) * 1000.0
                self._record_route_event(
                    selected_model_id=model_id,
                    selected_provider=provider_name,
                    tier=tier,
                    retries=retries,
                    fallback_used=False,
                    ttft_ms=ttft_ms if ttft_ms is not None else total_ms,
                    total_ms=total_ms,
                    status="ok",
                    response=last_chunk,
                )
                return
            except Exception as error:
                if not is_transient_error(error):
                    elapsed_ms = (perf_counter() - started) * 1000.0
                    self._record_route_event(
                        selected_model_id=model_id,
                        selected_provider=provider_name,
                        tier=tier,
                        retries=retries,
                        fallback_used=False,
                        ttft_ms=ttft_ms if ttft_ms is not None else elapsed_ms,
                        total_ms=elapsed_ms,
                        status="failed",
                        error_type=type(error).__name__,
                    )
                    raise
                if breaker is not None:
                    breaker.record_transient_failure(provider_name, model_id)
                if (
                    not yielded_any
                    and retries < max_retries
                    and (breaker is None or breaker.state_of(provider_name, model_id) != "open")
                ):
                    delay = compute_backoff_seconds(
                        retries, base_s, max_s, extract_retry_after_seconds(error)
                    )
                    retries += 1
                    if delay > 0:
                        await self._sleep_async(delay)
                    continue
                if not yielded_any:
                    fallback = self._build_fallback()
                    if fallback is not None:
                        fb_started = perf_counter()
                        fb_ttft_ms = None
                        fb_last_chunk = None
                        async for chunk in fallback.ainvoke_stream(messages, **kwargs):
                            if fb_ttft_ms is None:
                                fb_ttft_ms = (perf_counter() - fb_started) * 1000.0
                            fb_last_chunk = chunk
                            yield chunk
                        total_ms = (perf_counter() - started) * 1000.0
                        self._record_route_event(
                            selected_model_id=str(getattr(fallback, "id", "fallback")),
                            selected_provider=str(getattr(fallback, "provider", "fallback")),
                            tier="fallback",
                            retries=retries,
                            fallback_used=True,
                            ttft_ms=(
                                fb_ttft_ms
                                if fb_ttft_ms is not None
                                else (perf_counter() - fb_started) * 1000.0
                            ),
                            total_ms=total_ms,
                            status="ok",
                            response=fb_last_chunk,
                        )
                        return
                elapsed_ms = (perf_counter() - started) * 1000.0
                self._record_route_event(
                    selected_model_id=model_id,
                    selected_provider=provider_name,
                    tier=tier,
                    retries=retries,
                    fallback_used=False,
                    ttft_ms=ttft_ms if ttft_ms is not None else elapsed_ms,
                    total_ms=elapsed_ms,
                    status="failed",
                    error_type=type(error).__name__,
                )
                raise


def aggregate_routing_telemetry(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize tiered model routing, retries, fallbacks, circuit short-circuits, TTFT, and estimated cost."""
    tiers: dict[str, int] = {}
    ttfts: list[float] = []
    retries_total = 0
    fallback_count = 0
    short_circuits = 0
    cost_usd = 0.0
    for item in records:
        tier = str(item.get("tier", "reasoning"))
        tiers[tier] = tiers.get(tier, 0) + 1
        retries_total += int(item.get("retries", 0) or 0)
        if item.get("fallback_used"):
            fallback_count += 1
        if item.get("circuit_short_circuited"):
            short_circuits += 1
        cost_usd += float(item.get("estimated_cost_usd", 0.0) or 0.0)
        ttft = item.get("ttft_ms")
        if isinstance(ttft, (int, float)):
            ttfts.append(float(ttft))
    return {
        "total_calls": len(records),
        "tiers": tiers,
        "retries_total": retries_total,
        "fallback_count": fallback_count,
        "circuit_short_circuits": short_circuits,
        "estimated_cost_usd": round(cost_usd, 6),
        "avg_ttft_ms": round(sum(ttfts) / len(ttfts), 2) if ttfts else 0.0,
        "max_ttft_ms": round(max(ttfts), 2) if ttfts else 0.0,
        "calls": records,
    }
