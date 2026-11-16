import re

from agno.agent import Agent
from pydantic import BaseModel, Field

from devpilot_engine.analysis.contracts import MemoryCandidate
from devpilot_engine.analysis.models import make_model


def reject_sensitive(text: str):
    if re.search(
        r"(?i)(api[_ -]?key|authorization|password|密码|密钥|token)[\s\"']*(?:[:=：]|是|为)|sk-[a-zA-Z0-9_-]{12,}",
        text,
    ):
        raise ValueError("Memory input contains sensitive fields")


class Candidates(BaseModel):
    memories: list[MemoryCandidate] = Field(default_factory=list, max_length=8)


def literal_declarations(scope, message):
    """Recognize complete, supported declarations; never infer from substrings."""
    records, pending = {}, []
    for clause in (part.strip() for part in re.split(r"[，,。；;\n]", message)):
        if not clause:
            continue
        matched = False
        for pattern, kind, key, level in (
            (
                r"(?:请\s*)?(?:记住\s*)?(?:报告使用|报告用|输出使用)\s*(Markdown|JSON)",
                "user_preference",
                "output_format",
                "user",
            ),
            (
                r"(?:请\s*)?(?:记住\s*)?项目使用\s*(FastAPI|Django)",
                "project_fact",
                "framework",
                "project",
            ),
        ):
            match = re.fullmatch(pattern, clause, re.I)
            if match:
                value = {
                    "markdown": "Markdown",
                    "json": "JSON",
                    "fastapi": "FastAPI",
                    "django": "Django",
                }[match.group(1).casefold()]
                records[(kind, key)] = MemoryCandidate(
                    kind=kind,
                    key=key,
                    value=value,
                    scope=level,
                    source_type="user_explicit",
                    source_ref=scope.task_id,
                    source_quote=clause,
                )
                matched = True
                break
        if not matched:
            pending.append(clause)
    return list(records.values()), pending


class MemoryCapture:
    def __init__(self, settings):
        self.settings = settings

    async def extract(self, scope, message):
        reject_sensitive(message)
        if len(message) > 8000:
            raise ValueError("Memory input too large")
        explicit, pending = literal_declarations(scope, message)
        if explicit and not pending:
            return explicit
        agent = Agent(
            model=make_model(self.settings, "MemoryCapture"),
            output_schema=Candidates,
            use_json_mode=True,
            telemetry=False,
            instructions="仅提取用户明确陈述的稳定偏好或项目事实。闲聊、临时问题、推断不保存。user_preference 的 scope=user；project_fact 的 scope=project。key 使用 language/output_format/framework/database 等稳定键。source_type=user_explicit，source_ref 暂填 current，source_quote 必须逐字复制用户原文的连续子串，可直接使用原文中的 value；不得增删或归一化空格。value 优先用用户原文字符串。不得提取密码密钥。",
        )
        result = await agent.arun(message)
        output = result.content
        parsed = (
            output if isinstance(output, Candidates) else Candidates.model_validate_json(output)
        )
        valid = []
        for item in parsed.memories:
            if (
                item.kind == "task_episode"
                or not item.source_quote
                or item.source_quote not in message
                or item.value.casefold() not in item.source_quote.casefold()
            ):
                continue
            item.source_ref = scope.task_id
            reject_sensitive(item.model_dump_json())
            valid.append(item)
        explicit_keys = {(item.kind, item.key) for item in explicit}
        return ([item for item in valid if (item.kind, item.key) not in explicit_keys] + explicit)[
            -8:
        ]
