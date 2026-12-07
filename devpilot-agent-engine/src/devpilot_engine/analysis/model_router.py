"""Multi-model tiered routing, exponential backoff retry, and automatic fallback gateway."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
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
            settings.fast_model_api_key.get_secret_value() or settings.model_api_key.get_secret_value()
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
    if isinstance(error, (ContextBudgetExceeded, ValueError, PermissionError, KeyError, TypeError)):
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
    """Adds transient retry with exponential backoff, fallback model failover, and TTFT telemetry."""

    route_role: str = "Planner"
    route_tier: str = "reasoning"
    route_max_retries: int = 2
    route_retry_base_seconds: float = 0.5
    route_retry_max_seconds: float = 8.0
    fallback_model_factory: Callable[[], Any] | None = None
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
        error_type: str | None = None,
    ) -> None:
        if not hasattr(self, "routing_events") or self.routing_events is None:
            self.routing_events = []
        entry: dict[str, Any] = {
            "role": getattr(self, "route_role", getattr(self, "role_name", "unknown")),
            "tier": tier,
            "model_id": selected_model_id,
            "provider": selected_provider,
            "retries": retries,
            "fallback_used": fallback_used,
            "ttft_ms": round(max(0.0, ttft_ms), 2),
            "total_ms": round(max(0.0, total_ms), 2),
            "status": status,
        }
        if error_type:
            entry["error_type"] = error_type
        self.routing_events.append(entry)

    def _build_fallback(self):
        factory = getattr(self, "fallback_model_factory", None)
        return factory() if callable(factory) else None

    def invoke(self, messages, **kwargs):
        started = perf_counter()
        retries = 0
        max_retries = max(0, int(getattr(self, "route_max_retries", 2)))
        base_s = float(getattr(self, "route_retry_base_seconds", 0.5))
        max_s = float(getattr(self, "route_retry_max_seconds", 8.0))
        provider_name = str(getattr(self, "provider", "unknown"))
        model_id = str(getattr(self, "id", "unknown"))
        tier = str(getattr(self, "route_tier", "reasoning"))

        while True:
            try:
                response = super().invoke(messages, **kwargs)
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
                if retries < max_retries:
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

        while True:
            try:
                response = await super().ainvoke(messages, **kwargs)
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
                if retries < max_retries:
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
        ttft_ms: float | None = None
        provider_name = str(getattr(self, "provider", "unknown"))
        model_id = str(getattr(self, "id", "unknown"))
        tier = str(getattr(self, "route_tier", "reasoning"))
        async for chunk in super().ainvoke_stream(messages, **kwargs):
            if ttft_ms is None:
                ttft_ms = (perf_counter() - started) * 1000.0
            yield chunk
        total_ms = (perf_counter() - started) * 1000.0
        self._record_route_event(
            selected_model_id=model_id,
            selected_provider=provider_name,
            tier=tier,
            retries=0,
            fallback_used=False,
            ttft_ms=ttft_ms if ttft_ms is not None else total_ms,
            total_ms=total_ms,
            status="ok",
        )


def aggregate_routing_telemetry(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize tiered model routing, retries, fallbacks, and TTFT latency."""
    tiers: dict[str, int] = {}
    ttfts: list[float] = []
    retries_total = 0
    fallback_count = 0
    for item in records:
        tier = str(item.get("tier", "reasoning"))
        tiers[tier] = tiers.get(tier, 0) + 1
        retries_total += int(item.get("retries", 0) or 0)
        if item.get("fallback_used"):
            fallback_count += 1
        ttft = item.get("ttft_ms")
        if isinstance(ttft, (int, float)):
            ttfts.append(float(ttft))
    return {
        "total_calls": len(records),
        "tiers": tiers,
        "retries_total": retries_total,
        "fallback_count": fallback_count,
        "avg_ttft_ms": round(sum(ttfts) / len(ttfts), 2) if ttfts else 0.0,
        "max_ttft_ms": round(max(ttfts), 2) if ttfts else 0.0,
        "calls": records,
    }
