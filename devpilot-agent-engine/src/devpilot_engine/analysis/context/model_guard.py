from copy import copy

from agno.models.base import Model

from devpilot_engine.analysis.context.tokenizer import count_json_tokens, tokenizer_backend


class ContextBudgetExceeded(ValueError):
    """Refuse requests whose estimated full input exceeds the configured budget."""


class BudgetGuardMixin:
    input_budget: int = 12000
    observation_mask_keep_recent: int = 2
    observation_mask_min_tokens: int = 120

    def _mask_messages(self, messages):
        from devpilot_engine.analysis.context.manager import mask_tool_observations

        return mask_tool_observations(
            messages,
            keep_recent=max(1, int(getattr(self, "observation_mask_keep_recent", 2))),
            min_tokens=max(1, int(getattr(self, "observation_mask_min_tokens", 120))),
        )

    def _check_budget(self, messages, kwargs, *, masked_count: int = 0, masked_tokens_saved: int = 0):
        validator = getattr(self, "context_validator", None)
        if validator and not validator():
            raise ValueError("Context memory changed before model call")
        effective = []
        for message in messages:
            item = copy(message)
            item.content = message.get_content(
                use_compressed_content=bool(kwargs.get("compress_tool_results"))
            )
            item.compressed_content = None
            effective.append(item)
        agno_count = Model.count_tokens(
            self, effective, kwargs.get("tools"), kwargs.get("response_format")
        )
        local_count = count_json_tokens(
            [
                {"role": m.role, "content": m.content}
                for m in effective
            ]
        )
        count = max(agno_count, local_count)
        if not hasattr(self, "budget_checks"):
            self.budget_checks = []
        self.budget_checks.append(
            {
                "estimated_input_tokens": count,
                "budget": self.input_budget,
                "tokenizer_backend": tokenizer_backend(),
                "masked_tool_observations": masked_count,
                "masked_tokens_saved": masked_tokens_saved,
                "accepted": count <= self.input_budget,
            }
        )
        if count > self.input_budget:
            raise ContextBudgetExceeded(
                f"Estimated model input {count} exceeds budget {self.input_budget}"
            )
        guard = getattr(self, "execution_guard", None)
        return guard() if guard else None

    def _record(self, call_id, response=None, error=None):
        recorder = getattr(self, "provider_recorder", None)
        if recorder and call_id:
            recorder(call_id, response, error)

    def invoke(self, messages, **kwargs):
        masked_messages, masked_count, saved = self._mask_messages(messages)
        call_id = self._check_budget(
            masked_messages, kwargs, masked_count=masked_count, masked_tokens_saved=saved
        )
        try:
            response = super().invoke(masked_messages, **kwargs)
        except Exception as error:
            self._record(call_id, error=type(error).__name__)
            raise
        self._record(call_id, response)
        return response

    async def ainvoke(self, messages, **kwargs):
        masked_messages, masked_count, saved = self._mask_messages(messages)
        call_id = self._check_budget(
            masked_messages, kwargs, masked_count=masked_count, masked_tokens_saved=saved
        )
        try:
            response = await super().ainvoke(masked_messages, **kwargs)
        except Exception as error:
            self._record(call_id, error=type(error).__name__)
            raise
        self._record(call_id, response)
        return response

    def invoke_stream(self, messages, **kwargs):
        masked_messages, masked_count, saved = self._mask_messages(messages)
        self._check_budget(
            masked_messages, kwargs, masked_count=masked_count, masked_tokens_saved=saved
        )
        return super().invoke_stream(masked_messages, **kwargs)

    def ainvoke_stream(self, messages, **kwargs):
        masked_messages, masked_count, saved = self._mask_messages(messages)
        self._check_budget(
            masked_messages, kwargs, masked_count=masked_count, masked_tokens_saved=saved
        )
        return super().ainvoke_stream(masked_messages, **kwargs)
