import re
from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np
from agno.agent import Agent
from pydantic import BaseModel, Field

from devpilot_engine.analysis.contracts import MemoryCandidate, MemoryRecord
from devpilot_engine.analysis.models import make_model

_KEY_ALIAS_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"vector_store", "vector_db", "vectordb", "vector_database"}),
    frozenset({"database", "db", "relational_db", "primary_db"}),
    frozenset({"framework", "backend_framework", "web_framework"}),
    frozenset({"output_format", "report_format", "format"}),
    frozenset({"language", "response_language", "report_language"}),
)

_NEGATION_OR_QUESTION_RE = re.compile(
    r"(?:不[要再用是]|别用|勿用|是否|能不能|可以吗|[?？]|如果|假如)"
)


def reject_sensitive(text: str):
    if re.search(
        r"(?i)(api[_ -]?key|authorization|password|密码|密钥|token)[\s\"']*(?:[:=：]|是|为)|sk-[a-zA-Z0-9_-]{12,}",
        text,
    ):
        raise ValueError("Memory input contains sensitive fields")


class Candidates(BaseModel):
    memories: list[MemoryCandidate] = Field(default_factory=list, max_length=8)


@dataclass(frozen=True)
class MemoryConflict:
    existing_id: str
    existing_key: str
    existing_value: str
    incoming_key: str
    incoming_value: str
    reason: str
    similarity: float


def _same_key_group(key_a: str, key_b: str) -> bool:
    a, b = key_a.casefold().strip(), key_b.casefold().strip()
    if a == b:
        return True
    return any(a in group and b in group for group in _KEY_ALIAS_GROUPS)


def _cosine(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    a = np.asarray(vec_a, dtype=float)
    b = np.asarray(vec_b, dtype=float)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / denom)


def resolve_memory_conflicts(
    existing: Sequence[MemoryRecord],
    candidates: Sequence[MemoryCandidate],
    *,
    embed_fn: Callable[[str], Sequence[float]] | None = None,
    semantic_threshold: float = 0.82,
) -> tuple[list[MemoryCandidate], list[MemoryConflict]]:
    """Detect and canonicalize conflicting memories before upsert so contradictory facts merge cleanly."""
    resolved: list[MemoryCandidate] = []
    conflicts: list[MemoryConflict] = []
    existing_vecs: dict[str, Sequence[float]] = {}

    for candidate in candidates:
        matched: MemoryRecord | None = None
        reason = ""
        similarity = 0.0

        scoped_existing = [
            rec
            for rec in existing
            if rec.kind == candidate.kind and rec.scope == candidate.scope
        ]

        for rec in scoped_existing:
            if _same_key_group(rec.key, candidate.key):
                matched = rec
                reason = "same_key" if rec.key == candidate.key else "key_alias"
                similarity = 1.0
                break

        if matched is None and embed_fn is not None and scoped_existing:
            cand_vec = embed_fn(f"{candidate.key}: {candidate.value}")
            best_sim = 0.0
            best_rec: MemoryRecord | None = None
            for rec in scoped_existing:
                if rec.id not in existing_vecs:
                    existing_vecs[rec.id] = embed_fn(f"{rec.key}: {rec.value}")
                sim = _cosine(cand_vec, existing_vecs[rec.id])
                if sim > best_sim:
                    best_sim = sim
                    best_rec = rec
            if best_rec is not None and best_sim >= semantic_threshold:
                matched = best_rec
                reason = "semantic_overlap"
                similarity = round(best_sim, 4)

        if matched is not None and matched.value.casefold() != candidate.value.casefold():
            conflicts.append(
                MemoryConflict(
                    existing_id=matched.id,
                    existing_key=matched.key,
                    existing_value=matched.value,
                    incoming_key=candidate.key,
                    incoming_value=candidate.value,
                    reason=reason,
                    similarity=similarity,
                )
            )
            if matched.key != candidate.key:
                candidate = candidate.model_copy(update={"key": matched.key})

        resolved.append(candidate)

    return resolved, conflicts


def literal_declarations(scope, message):
    """Recognize complete, supported declarations; never infer from substrings or negations."""
    records, pending = {}, []
    canonical_values = {
        "markdown": "Markdown",
        "json": "JSON",
        "中文": "中文",
        "english": "English",
        "英文": "English",
        "fastapi": "FastAPI",
        "django": "Django",
        "spring boot": "Spring Boot",
        "next.js": "Next.js",
        "react": "React",
        "mysql": "MySQL",
        "postgresql": "PostgreSQL",
        "postgres": "PostgreSQL",
        "sqlite": "SQLite",
        "redis": "Redis",
        "milvus": "Milvus",
        "qdrant": "Qdrant",
        "lancedb": "LanceDB",
        "pgvector": "pgvector",
    }
    rules = (
        (
            r"(?:请\s*)?(?:记住\s*)?(?:报告使用|报告用|输出使用)\s*(Markdown|JSON)",
            "user_preference",
            "output_format",
            "user",
        ),
        (
            r"(?:请\s*)?(?:记住\s*)?(?:回答使用|回复使用|语言使用|使用)\s*(中文|English|英文)(?:\s*回复|\s*输出)?",
            "user_preference",
            "language",
            "user",
        ),
        (
            r"(?:请\s*)?(?:记住\s*)?项目(?:使用|改用)\s*(FastAPI|Django|Spring Boot|Next\.js|React)",
            "project_fact",
            "framework",
            "project",
        ),
        (
            r"(?:请\s*)?(?:记住\s*)?(?:项目)?数据库(?:使用|改用)\s*(MySQL|PostgreSQL|Postgres|SQLite|Redis)",
            "project_fact",
            "database",
            "project",
        ),
        (
            r"(?:请\s*)?(?:记住\s*)?(?:项目)?向量库(?:使用|改用)\s*(Milvus|Qdrant|LanceDB|pgvector)",
            "project_fact",
            "vector_store",
            "project",
        ),
    )

    for clause in (part.strip() for part in re.split(r"[，,。；;\n]", message)):
        if not clause:
            continue
        if _NEGATION_OR_QUESTION_RE.search(clause):
            pending.append(clause)
            continue
        matched = False
        for pattern, kind, key, level in rules:
            match = re.fullmatch(pattern, clause, re.I)
            if match:
                raw_val = match.group(1)
                value = canonical_values.get(raw_val.casefold(), raw_val)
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
            instructions="仅提取用户明确陈述的稳定偏好或项目事实。闲聊、临时问题、推断不保存。user_preference 的 scope=user；project_fact 的 scope=project。key 使用 language/output_format/framework/database/vector_store 等稳定键。source_type=user_explicit，source_ref 暂填 current，source_quote 必须逐字复制用户原文的连续子串，可直接使用原文中的 value；不得增删或归一化空格。value 优先用用户原文字符串。不得提取密码密钥。",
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
