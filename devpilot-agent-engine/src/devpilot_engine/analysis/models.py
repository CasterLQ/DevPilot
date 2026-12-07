"""Explicit offline model double; Agno still owns agent execution and tool dispatch."""

import json
from dataclasses import dataclass
from uuid import uuid4

from agno.models.base import Model
from agno.models.deepseek import DeepSeek
from agno.models.openai import OpenAIChat
from agno.models.response import ModelResponse

from devpilot_engine.analysis.config import Settings
from devpilot_engine.analysis.context.model_guard import BudgetGuardMixin
from devpilot_engine.analysis.tool_policy import InitialToolMixin


@dataclass
class DemoModel(Model):
    id: str = "devpilot-offline-mock"
    provider: str = "mock"
    role_name: str = "Planner"

    def invoke(self, messages, **kwargs):
        if self.role_name == "EvidenceVerifier":
            # Offline double checks wiring only; semantic quality needs real evaluation.
            data = json.loads(next(m.content for m in reversed(messages) if m.role == "user"))
            pairs = [
                [i, j]
                for i, issue in enumerate(data["review_report"]["issues"])
                for j, _ in enumerate(issue["evidence"])
            ]
            return ModelResponse(
                role="assistant",
                content=json.dumps(
                    {
                        "checked_pairs": pairs,
                        "unsupported_citations": [],
                        "recommended_verdict": getattr(
                            self, "fixture_recommended_verdict", "insufficient_evidence"
                        ),
                        "decision_feedback": "Offline scope fixture; no semantic quality judgement",
                        "preference_conflicts": [],
                    }
                ),
            )
        if self.role_name == "MemorySearch":
            import re

            text = next(m.content for m in messages if m.role == "system")
            selected = []
            for memory_id, content in re.findall(r"ID: ([^\n]+)\nMemory: ([^\n]+)", text):
                if any(
                    word in content
                    for word in ("output_format", "language", "framework", "database")
                ):
                    selected.append(memory_id)
            return ModelResponse(role="assistant", content=json.dumps({"memory_ids": selected}))
        if self.role_name == "ContextSummary":
            data = json.loads(next(m.content for m in reversed(messages) if m.role == "user"))
            return ModelResponse(
                role="assistant",
                content=json.dumps(
                    {"summary": data["text"][:180], "source_refs": data["source_refs"]},
                    ensure_ascii=False,
                ),
            )
        if self.role_name == "ToolCompression":
            return ModelResponse(role="assistant", content=messages[-1].content[:180])
        if self.role_name == "MemoryCapture":
            import re

            text = next(m.content for m in reversed(messages) if m.role == "user")
            candidates = []
            for key, pattern, kind in [
                ("language", r"(?:负责|偏好|优先使用)\s*(Python|Java|Go)", "user_preference"),
                (
                    "output_format",
                    r"(?:报告使用|报告用|输出使用|偏好)\s*(Markdown|JSON)",
                    "user_preference",
                ),
                ("framework", r"项目使用\s*(FastAPI|Django)", "project_fact"),
                ("database", r"(?:和|使用)\s*(PostgreSQL|SQLite)", "project_fact"),
            ]:
                match = re.search(pattern, text, re.I)
                if match:
                    candidates.append(
                        dict(
                            kind=kind,
                            key=key,
                            value=match.group(1),
                            scope="user" if kind == "user_preference" else "project",
                            source_type="user_explicit",
                            source_ref="current",
                            source_quote=match.group(0),
                        )
                    )
            return ModelResponse(
                role="assistant", content=json.dumps({"memories": candidates}, ensure_ascii=False)
            )
        state = json.loads(next(m.content for m in reversed(messages) if m.role == "user"))
        tool_messages = [m for m in messages if m.role == "tool"]
        calls = []
        if self.role_name == "Research" and not tool_messages:
            calls = [("search_project_knowledge", {"query": state["goal"]})]
        elif self.role_name == "Developer":
            if not tool_messages:
                calls = [("collect_project_evidence", {})]
            elif len(tool_messages) == 1:
                # Exercise autonomous multi-step follow-up exploration when source code files exist.
                try:
                    first_payload = json.loads(tool_messages[0].content or "{}")
                except ValueError:
                    first_payload = {}
                files = (first_payload.get("project") or {}).get("files") or []
                code_files = [
                    f
                    for f in files
                    if f.endswith((".py", ".java", ".ts", ".tsx", ".js", ".go"))
                ]
                if code_files:
                    calls = [
                        (
                            "read_file_lines",
                            {"path": code_files[0], "start_line": 1, "end_line": 80},
                        )
                    ]
        if calls:
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": str(uuid4()),
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }
                    for name, args in calls
                ],
            )
        if self.role_name == "Planner":
            from devpilot_engine.analysis.planning import demo_plan

            output = demo_plan(state["goal"])
        elif self.role_name in {"Research", "Developer"}:
            output = {"summary": "已获取工具证据；离线 Mock 不评估模型推理质量。"}
        else:
            docs = state.get("documents", [])
            snapshot = state.get("snapshot", {})
            issues = sorted(
                [i for i in snapshot.get("issues", []) if i.get("state") == "open"],
                key=lambda i: i.get("severity", 0),
                reverse=True,
            )[:3]
            output = {
                "issues": [
                    {
                        "title": i["title"],
                        "evidence": [i.get("source", f"mock:issue:{i['id']}")]
                        + [d.get("evidence_id", d["source"]) for d in docs],
                        "recommendation": i.get(
                            "recommendation",
                            "核验 Issue 描述并复现问题，确认影响范围后提出修复方案。",
                        ),
                    }
                    for i in issues
                ],
                "limitations": [
                    "离线 Mock 模型，不评估推理质量；仓库数据模式：" + snapshot.get("mode", "mock")
                ],
            }
            if not issues and docs:
                output["issues"] = [
                    {
                        "title": "项目知识回答（离线模板）",
                        "evidence": [d.get("evidence_id", d["source"]) for d in docs],
                        "recommendation": docs[0]["content"][:500],
                    }
                ]
            elif not issues:
                code_ev = (state.get("file_evidence") or {}).get("code_evidence") or []
                pr_files = (
                    ((state.get("snapshot") or {}).get("pr_detail") or {}).get("files") or []
                )
                refs = [
                    c["evidence_id"] for c in code_ev if isinstance(c, dict) and c.get("evidence_id")
                ] + [
                    f["source"] for f in pr_files if isinstance(f, dict) and f.get("source")
                ]
                if refs:
                    output["issues"] = [
                        {
                            "title": "代码与 PR 只读分析（离线模板）",
                            "evidence": refs[:5],
                            "recommendation": "已定位关键代码与 PR 变更片段，请结合真实模型深入评审。",
                        }
                    ]
            has_evidence = bool(output["issues"])
            output = {
                "verdict": "accept" if has_evidence else "insufficient_evidence",
                "candidate_supported": has_evidence
                if state.get("review_mode") == "candidate_review"
                else None,
                "report": output,
                "missing_evidence": [] if has_evidence else ["No retrieved evidence"],
                "retrieval_queries": [],
            }
        return ModelResponse(role="assistant", content=json.dumps(output, ensure_ascii=False))

    async def ainvoke(self, messages, **kwargs):
        return self.invoke(messages, **kwargs)

    def invoke_stream(self, messages, **kwargs):
        yield self.invoke(messages, **kwargs)

    async def ainvoke_stream(self, messages, **kwargs):
        yield self.invoke(messages, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


class GuardedDemoModel(InitialToolMixin, BudgetGuardMixin, DemoModel):
    async def ainvoke(self, messages, **kwargs):
        return self.invoke(messages, **kwargs)


class GuardedDeepSeek(InitialToolMixin, BudgetGuardMixin, DeepSeek):
    pass


class GuardedOpenAIChat(InitialToolMixin, BudgetGuardMixin, OpenAIChat):
    pass


def make_model(settings: Settings, role: str) -> Model:
    if settings.model_provider == "mock":
        model = GuardedDemoModel(role_name=role)
    elif settings.model_provider == "deepseek":
        model = GuardedDeepSeek(
            id=settings.model_id,
            api_key=settings.model_api_key.get_secret_value(),
            base_url=settings.model_base_url or "https://api.deepseek.com",
            use_thinking=False,
            timeout=45,
            max_retries=0,
            max_tokens=settings.model_max_output_tokens,
        )
    else:
        model = GuardedOpenAIChat(
            id=settings.model_id,
            api_key=settings.model_api_key.get_secret_value(),
            base_url=settings.model_base_url or None,
            timeout=45,
            max_retries=0,
            max_tokens=settings.model_max_output_tokens,
        )
    model.execution_guard = lambda: settings.execution_guard(role)
    model.provider_recorder = lambda call_id, response, error=None: settings.provider_recorder(
        role, call_id, response, error
    )
    model.input_budget = settings.context_token_budget
    model.initial_required_tool = (
        "search_project_knowledge"
        if role == "Research"
        else "collect_project_evidence"
        if role == "Developer"
        else None
    )
    model.budget_checks = []
    return model
