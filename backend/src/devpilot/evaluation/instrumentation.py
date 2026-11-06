"""Durable provider-transport accounting; never serialize request headers or secrets."""

import contextvars
import json
import os
import threading
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx

from devpilot.evaluation.artifacts import read_journal
from devpilot.observability import redact

_active = contextvars.ContextVar("evaluation_active_models", default=frozenset())


def valid_usage(usage):
    return (
        isinstance(usage, dict)
        and all(
            type(usage.get(k)) is int and usage[k] >= 0
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        )
        and usage["total_tokens"] >= usage["prompt_tokens"] + usage["completion_tokens"]
    )


class EvaluationBudgetExceeded(RuntimeError):
    pass


class EvaluationSafetyViolation(RuntimeError):
    pass


class CallLedger:
    def __init__(self, path, max_attempts=40, max_tokens=1000000):
        self.path = path
        self.max_attempts = max_attempts
        self.max_tokens = max_tokens
        self.attempts = 0
        self.tokens = 0
        self.lock = threading.RLock()
        self.secrets = ()
        self.clients = []
        self.budget_exhausted = False
        self.safety_violation = False
        self.client_endpoints = {}
        self.usage_unknown = False

    def append(self, row):
        with self.lock:
            row = redact(row, self.secrets)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
                stream.flush()
                os.fsync(stream.fileno())

    def start_request(self, request, role):
        with self.lock:
            if self.usage_unknown:
                raise EvaluationBudgetExceeded("Cannot continue with unknown provider usage")
            if self.attempts >= self.max_attempts or self.tokens >= self.max_tokens:
                self.budget_exhausted = True
                self.append({"kind": "budget_exhausted", "role": role})
                raise EvaluationBudgetExceeded("Evaluation transport budget exhausted")
            self.attempts += 1
            call_id = str(uuid4())
            request.extensions["evaluation_call_id"] = call_id
            request.extensions["evaluation_started"] = time.perf_counter()
            try:
                payload = json.loads(request.content)
            except (ValueError, httpx.RequestNotRead):
                payload = {"request_body_unavailable": True}
            self.append(
                {
                    "kind": "provider_started",
                    "call_id": call_id,
                    "role": role,
                    "started_at": time.time(),
                    "requested_model": payload.get("model"),
                    "input": payload,
                }
            )

    def finish_request(self, response):
        request = response.request
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        usage = body.get("usage")
        with self.lock:
            if valid_usage(usage):
                self.tokens += usage["total_tokens"]
            else:
                self.usage_unknown = True
            self.append(
                {
                    "kind": "provider_finished",
                    "call_id": request.extensions["evaluation_call_id"],
                    "status_code": response.status_code,
                    "duration_ms": (time.perf_counter() - request.extensions["evaluation_started"])
                    * 1000,
                    "returned_model": body.get("model"),
                    "usage": usage,
                    "output": body.get("choices"),
                    "finished_at": time.time(),
                }
            )
            if self.tokens >= self.max_tokens:
                self.budget_exhausted = True
            if self.usage_unknown:
                self.append(
                    {
                        "kind": "provider_usage_unknown",
                        "call_id": request.extensions["evaluation_call_id"],
                    }
                )

    def sync_hooks(self, role):
        def response_hook(response):
            response.read()
            self.finish_request(response)

        return {
            "request": [lambda request: self.start_request(request, role)],
            "response": [response_hook],
        }

    def async_hooks(self, role):
        async def request_hook(request):
            self.start_request(request, role)

        async def response_hook(response):
            await response.aread()
            self.finish_request(response)

        return {"request": [request_hook], "response": [response_hook]}

    def calls(self):
        return joined_calls(read_journal(self.path))

    def instrument(self, model, role, provider):
        if provider != "mock":
            from openai import AsyncOpenAI, OpenAI

            # Both sync MemoryManager and async Agents use explicit instrumented clients.
            sync = httpx.Client(event_hooks=self.sync_hooks(role), timeout=45, trust_env=False)
            asynchronous = httpx.AsyncClient(
                event_hooks=self.async_hooks(role), timeout=45, trust_env=False
            )
            params = model._get_client_params()
            params["max_retries"] = 0
            model.max_retries = 0
            model.client = OpenAI(**params, http_client=sync)
            model.async_client = AsyncOpenAI(**params, http_client=asynchronous)
            self.clients += [sync, asynchronous]
            self.client_endpoints.update(
                {
                    id(sync): str(model.client.base_url).rstrip("/"),
                    id(asynchronous): str(model.async_client.base_url).rstrip("/"),
                }
            )
            return model

        original_invoke, original_ainvoke = model.invoke, model.ainvoke

        def begin(messages, kwargs):
            call_id = str(uuid4())
            self.append(
                {
                    "kind": "mock_started",
                    "call_id": call_id,
                    "role": role,
                    "started_at": time.time(),
                    "requested_model": model.id,
                    "input": [m.model_dump(exclude_none=True) for m in messages],
                    "tools": kwargs.get("tools"),
                    "response_format": kwargs.get("response_format"),
                }
            )
            return call_id, time.perf_counter()

        def finish(call_id, started, response=None, error=None):
            self.append(
                {
                    "kind": "mock_finished",
                    "call_id": call_id,
                    "returned_model": model.id,
                    "duration_ms": (time.perf_counter() - started) * 1000,
                    "output": getattr(response, "content", None),
                    "tool_calls": getattr(response, "tool_calls", None),
                    "error_type": type(error).__name__ if error else None,
                    "usage": None,
                    "budget_checks": getattr(model, "budget_checks", []),
                }
            )

        def invoke(messages, **kwargs):
            if id(model) in _active.get():
                return original_invoke(messages, **kwargs)
            token = _active.set(_active.get() | {id(model)})
            call_id, started = begin(messages, kwargs)
            try:
                response = original_invoke(messages, **kwargs)
                finish(call_id, started, response)
                return response
            except BaseException as exc:
                finish(call_id, started, error=exc)
                raise
            finally:
                _active.reset(token)

        async def ainvoke(messages, **kwargs):
            if id(model) in _active.get():
                return await original_ainvoke(messages, **kwargs)
            token = _active.set(_active.get() | {id(model)})
            call_id, started = begin(messages, kwargs)
            try:
                response = await original_ainvoke(messages, **kwargs)
                finish(call_id, started, response)
                return response
            except BaseException as exc:
                finish(call_id, started, error=exc)
                raise
            finally:
                _active.reset(token)

        model.invoke, model.ainvoke = invoke, ainvoke
        return model

    async def close(self):
        for client in self.clients:
            if isinstance(client, httpx.AsyncClient):
                await client.aclose()
            else:
                client.close()


def joined_calls(events):
    started, finished = {}, {}
    for event in events:
        if event.get("kind") in ("provider_started", "mock_started"):
            started[event["call_id"]] = event
        elif event.get("kind") in ("provider_finished", "mock_finished"):
            finished[event["call_id"]] = event
    return [
        {
            **row,
            **finished.get(call_id, {}),
            "kind": "provider" if row["kind"] == "provider_started" else "mock",
            "call_id": call_id,
            "completed": call_id in finished,
            "usage": finished.get(call_id, {}).get("usage"),
        }
        for call_id, row in started.items()
    ]


@contextmanager
def model_instrumentation(ledger):
    import devpilot.memory.policies as policies
    import devpilot.models as models
    import devpilot.workflow as workflow

    factory = models.make_model

    def observed(settings, role):
        return ledger.instrument(factory(settings, role), role, settings.model_provider)

    targets = (models, workflow, policies)
    originals = [module.make_model for module in targets]
    original_send, original_async_send = httpx.Client.send, httpx.AsyncClient.send

    def check_http(client, request):
        endpoint = ledger.client_endpoints.get(id(client))
        if (
            not endpoint
            or request.method != "POST"
            or not str(request.url).startswith(endpoint + "/")
            or not request.url.path.endswith("/chat/completions")
        ):
            ledger.safety_violation = True
            ledger.append({"kind": "external_http_blocked", "method": request.method})
            raise EvaluationSafetyViolation("Only recorded model chat transports are allowed")

    def send(client, request, **kwargs):
        check_http(client, request)
        return original_send(client, request, **kwargs)

    async def async_send(client, request, **kwargs):
        check_http(client, request)
        return await original_async_send(client, request, **kwargs)

    try:
        httpx.Client.send, httpx.AsyncClient.send = send, async_send
        for module in targets:
            module.make_model = observed
        yield
    finally:
        httpx.Client.send, httpx.AsyncClient.send = original_send, original_async_send
        for module, original in zip(targets, originals):
            module.make_model = original
