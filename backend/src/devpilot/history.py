import re
import time

from agno.db.base import SessionType

from devpilot.contracts import MemoryCandidate, ResolvedGoal, TaskEpisode


class HistoryService:
    def __init__(self, store):
        self.store = store

    def save(self, scope, goal, report, run_id, outcome="completed"):
        # Do not preserve user preferences or raw user messages in reusable summaries.
        references = sorted({r for issue in report.get("issues", []) for r in issue["evidence"]})
        # Titles are untrusted model prose and can contain credentials or field
        # descriptions that look like credentials. Native runs retain the full
        # report; reusable memory only needs outcome and provenance metadata.
        summary = (
            f"分析结果：{outcome}；结论{len(report.get('issues', []))}条；来源{len(references)}项。"
        )
        episode = TaskEpisode(
            task_id=scope.task_id,
            project_id=scope.project_id,
            goal=goal,
            outcome=outcome,
            summary=summary,
            evidence_refs=references,
            source_run_id=run_id,
            updated_at=time.time(),
        )
        self.store.upsert(
            scope,
            MemoryCandidate(
                kind="task_episode",
                key=scope.task_id,
                value=episode.model_dump_json(),
                scope="project",
                source_type="task_execution",
                source_ref=run_id,
                source_quote="",
            ),
        )

    def previous(self, scope):
        for item in self.store.list(scope, "task_episode"):
            episode = TaskEpisode.model_validate_json(item.value)
            if episode.outcome == "completed" and episode.project_id == scope.project_id:
                return episode
        if scope.project_id == "default":
            sessions = self.store.manager.db.get_sessions(
                session_type=SessionType.WORKFLOW,
                user_id=scope.user_id,
                component_id="devpilot-analysis",
                limit=20,
                sort_order="desc",
            )
            candidates = []
            for session in sessions:
                for run in session.runs or []:
                    report = run.content
                    if (
                        getattr(run.status, "value", run.status) != "COMPLETED"
                        or not isinstance(report, dict)
                        or "project_id" in report
                    ):
                        continue
                    if report.get("trace") != ["Planner", "Research", "Developer", "Reviewer"]:
                        continue
                    try:
                        refs = sorted(
                            {
                                ref
                                for item in report["issues"]
                                for ref in item["evidence"]
                                if isinstance(ref, str)
                            }
                        )
                    except (KeyError, TypeError):
                        continue
                    candidates.append(
                        TaskEpisode(
                            task_id=run.run_id,
                            project_id="default",
                            goal="旧版研发分析",
                            outcome="completed",
                            summary="",
                            evidence_refs=refs,
                            source_run_id=run.run_id,
                            updated_at=run.created_at or 0,
                        )
                    )
            if candidates:
                return max(candidates, key=lambda x: x.updated_at)
        return None

    def resolve_goal(self, scope, message):
        if not re.search(r"上次|之前的(?:项目|任务|分析)|^\s*继续(?:分析|排查|检查|上次)", message):
            return ResolvedGoal(goal=message)
        episode = self.previous(scope)
        if not episode:
            return ResolvedGoal(goal=message, needs_clarification=True)
        # Reconstruct from task evidence summary, never replay old preference-bearing prompts.
        return ResolvedGoal(
            goal=f"继续分析项目任务。历史证据引用：{', '.join(episode.evidence_refs)}。本轮要求：{message}",
            continuation_of=episode.source_run_id,
        )

    def load(self, scope, limit=10):
        # Preference-bearing free text is intentionally excluded from reusable history.
        items = []
        for record in self.store.list(scope, "task_episode")[: min(limit, 20)]:
            episode = TaskEpisode.model_validate_json(record.value)
            items.append(
                {
                    "source_run_id": episode.source_run_id,
                    "content": f"Task outcome: {episode.outcome}",
                    "source_refs": episode.evidence_refs,
                }
            )
        return list(reversed(items))
