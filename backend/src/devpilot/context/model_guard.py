from copy import copy

from agno.models.base import Model


class ContextBudgetExceeded(ValueError):
    """Refuse requests whose estimated full input exceeds the configured budget."""


class BudgetGuardMixin:
    input_budget: int = 12000

    def _check_budget(self, messages, kwargs):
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
        count = Model.count_tokens(
            self, effective, kwargs.get("tools"), kwargs.get("response_format")
        )
        if not hasattr(self, "budget_checks"):
            self.budget_checks = []
        self.budget_checks.append(
            {
                "estimated_input_tokens": count,
                "budget": self.input_budget,
                "accepted": count <= self.input_budget,
            }
        )
        if count > self.input_budget:
            raise ContextBudgetExceeded(
                f"Estimated model input {count} exceeds budget {self.input_budget}"
            )

    def invoke(self, messages, **kwargs):
        self._check_budget(messages, kwargs)
        return super().invoke(messages, **kwargs)

    async def ainvoke(self, messages, **kwargs):
        self._check_budget(messages, kwargs)
        return await super().ainvoke(messages, **kwargs)

    def invoke_stream(self, messages, **kwargs):
        self._check_budget(messages, kwargs)
        return super().invoke_stream(messages, **kwargs)

    def ainvoke_stream(self, messages, **kwargs):
        self._check_budget(messages, kwargs)
        return super().ainvoke_stream(messages, **kwargs)
