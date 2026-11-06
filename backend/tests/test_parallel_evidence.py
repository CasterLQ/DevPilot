import asyncio

import pytest
from agno.agent import Agent

from devpilot.workflow import build_workflow


@pytest.mark.asyncio
async def test_native_parallel_branches_overlap_at_barrier(
    p14_settings, p14_knowledge, monkeypatch
):
    original = Agent.arun
    entered = {role: asyncio.Event() for role in ("Research", "Developer")}

    async def at_barrier(self, *args, **kwargs):
        if self.name in entered:
            entered[self.name].set()
            other = "Developer" if self.name == "Research" else "Research"
            await asyncio.wait_for(entered[other].wait(), timeout=5)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(Agent, "arun", at_barrier)
    report = (
        await build_workflow(p14_settings, p14_knowledge).arun("分析仓库", user_id="parallel")
    ).content
    assert all(event.is_set() for event in entered.values())
    assert {"Research", "Developer"} <= set(report["context_manifest"])
    assert report["task_completed"]


def test_merge_deduplicates_and_rejects_foreign_scope():
    from devpilot.planning import BranchResult, merge_evidence

    scope = dict(user_id="one", project_id="p", session_id="s", task_id="t")
    doc = dict(source="a.md", content="fact")
    first = BranchResult(scope=scope, documents=[doc])
    same = BranchResult(scope=scope, documents=[doc, {**doc, "content": "new fact"}])
    assert len(merge_evidence([first, same]).documents) == 2
    for key in scope:
        foreign = BranchResult(scope={**scope, key: "different"}, documents=[doc])
        with pytest.raises(ValueError, match="scope"):
            merge_evidence([first, foreign])


@pytest.mark.asyncio
async def test_concurrent_tasks_keep_separate_evidence(p14_settings, monkeypatch):
    class Knowledge:
        def search(self, query):
            return [{"source": query + ".md", "content": query, "score": 1.0}]

    flow = build_workflow(p14_settings, Knowledge())
    one, two = await asyncio.gather(
        flow.arun("alpha repo", user_id="one"), flow.arun("beta repo", user_id="two")
    )
    for result, topic, foreign in ((one, "alpha", "beta"), (two, "beta", "alpha")):
        assert all(
            topic in doc["content"] and foreign not in doc["content"]
            for doc in result.content["documents"]
        )
    assert one.content["task_id"] != two.content["task_id"]
