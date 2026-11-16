"""Application-owned initial tool requirement, bounded by the supplied tools."""


class InitialToolMixin:
    initial_required_tool: str | None = None

    def _initial_tool(self, messages, kwargs):
        required = self.initial_required_tool
        available = {
            t.get("function", {}).get("name")
            for t in (kwargs.get("tools") or [])
            if isinstance(t, dict)
        }
        if (
            required
            and required in available
            and kwargs.get("tool_choice") != "none"
            and not any(m.role == "tool" for m in messages)
        ):
            kwargs["tool_choice"] = {"type": "function", "function": {"name": required}}
        return kwargs

    def invoke(self, messages, **kwargs):
        return super().invoke(messages, **self._initial_tool(messages, kwargs))

    async def ainvoke(self, messages, **kwargs):
        return await super().ainvoke(messages, **self._initial_tool(messages, kwargs))

    def invoke_stream(self, messages, **kwargs):
        return super().invoke_stream(messages, **self._initial_tool(messages, kwargs))

    def ainvoke_stream(self, messages, **kwargs):
        return super().ainvoke_stream(messages, **self._initial_tool(messages, kwargs))
