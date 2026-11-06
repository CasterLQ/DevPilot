"""Explicit mock/live acceptance of scoped context, using isolated temporary data."""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from agno.agent import Agent
from agno.compression.manager import CompressionManager
from agno.models.message import Message

from devpilot.config import ARTIFACTS_DIR, Settings
from devpilot.context.contracts import ProtectedContext
from devpilot.context.manager import ContextManager
from devpilot.context.model_guard import ContextBudgetExceeded
from devpilot.contracts import MemoryCandidate, TaskScope
from devpilot.memory.service import MemoryService
from devpilot.models import make_model


async def run(args):
    options = dict(
        database_url="sqlite:///" + (args.directory / "state.db").as_posix(),
        context_token_budget=2000,
    )
    settings = (
        Settings(**options)
        if args.mode == "live"
        else Settings(_env_file=None, model_provider="mock", **options)
    )
    if args.mode == "live" and settings.model_provider == "mock":
        raise ValueError("Online model required")
    service = MemoryService(settings)
    scope = TaskScope(
        user_id="p12-acceptance", project_id="default", session_id="ctx", task_id="ctx-task"
    )
    manager = ContextManager(settings, service.store)
    marker = args.directory / "snapshot.txt"
    if args.phase == "write":
        service.store.upsert(
            scope,
            MemoryCandidate(
                kind="user_preference",
                key="output_format",
                value="Markdown",
                scope="user",
                source_type="user_explicit",
                source_ref="turn",
                source_quote="Markdown",
            ),
        )
        service.store.upsert(
            scope,
            MemoryCandidate(
                kind="user_preference",
                key="hobby",
                value="喜欢钓鱼",
                scope="user",
                source_type="user_explicit",
                source_ref="turn",
                source_quote="喜欢钓鱼",
            ),
        )
        selected = await service.recall(scope, "分析 Python 研发仓库并生成技术报告")
        assert any(m.key == "output_format" for m in selected)
        assert all(m.key != "hobby" for m in selected)
        protected = ProtectedContext(
            goal="分析数据库事务回滚",
            constraints=["只读"],
            facts=["SQLite"],
            todos=["核验异常路径"],
            evidence_refs=["database.md"],
        )
        bundle = await manager.prepare(
            scope,
            "Reviewer",
            protected,
            memories=selected,
            history=[
                {
                    "source_run_id": "history-task",
                    "content": "历史任务的事务调查记录，连接需要释放。" * 600,
                    "source_refs": ["database.md"],
                }
            ],
        )
        assert bundle.manifest.actions and bundle.estimated_tokens <= 2000
        marker.write_text(bundle.snapshot_ref)
        native = CompressionManager(
            model=make_model(settings, "ToolCompression"), compress_tool_results_limit=1
        )
        messages = [
            Message(
                role="tool",
                tool_name="read_project_file",
                content="source: database.md; transaction rollback must happen on failure. "
                + "Repeated log noise. " * 180,
            )
        ]
        await native.acompress(messages)
        assert native.stats["tool_results_compressed"] == 1
        assert "database.md" in messages[0].compressed_content
        (args.directory / "native.json").write_text(json.dumps(native.stats))
    else:
        bundle = await manager.rebuild(scope, marker.read_text())
        assert bundle.protected.constraints == ["只读"] and bundle.protected.evidence_refs == [
            "database.md"
        ]
        restored_model = make_model(settings, "Planner")
        restored_model.context_validator = lambda: (
            manager.fingerprint(scope) == bundle.memory_fingerprint
        )
        restored = await Agent(
            model=restored_model,
            instructions="Create a concise plan for goal using protected constraints. Return JSON.",
            telemetry=False,
        ).arun(json.dumps(bundle.payload, ensure_ascii=False))
        assert restored.content and restored_model.budget_checks
        with_ref = next(m for m in service.store.list(scope) if m.key == "output_format")
        service.store.delete(scope, with_ref.id)
        rejected = False
        try:
            await manager.rebuild(scope, marker.read_text())
        except ValueError:
            rejected = True
        assert rejected
        guard = make_model(settings, "Planner")
        overflow = False
        try:
            await guard.ainvoke([Message(role="user", content="超预算" * 10000)])
        except ContextBudgetExceeded:
            overflow = True
        assert overflow
        report = {
            "provider": settings.model_provider,
            "estimated_tokens": bundle.estimated_tokens,
            "budget": 2000,
            "actions": bundle.manifest.actions,
            "cross_process_rebuild": True,
            "rebuilt_model_call": True,
            "protected_preserved": True,
            "deleted_memory_snapshot_rejected": True,
            "provider_overflow_rejected": True,
            "native_compression": json.loads((args.directory / "native.json").read_text()),
        }
        (args.directory / "result.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--phase", choices=["write", "read"])
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "p12-context.json"))
    args = parser.parse_args()
    if args.phase:
        asyncio.run(run(args))
        return
    with tempfile.TemporaryDirectory(prefix="devpilot-p12-") as folder:
        for phase in ("write", "read"):
            result = subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--mode",
                    args.mode,
                    "--phase",
                    phase,
                    "--directory",
                    folder,
                ],
                capture_output=True,
                timeout=360,
            )
            if result.returncode:
                # Diagnostics are intentionally not echoed; no configuration or secrets in output.
                raise RuntimeError(f"Context acceptance {phase} failed: exit {result.returncode}")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            (Path(folder) / "result.json").read_text(encoding="utf-8"), encoding="utf-8"
        )
        print(
            "Context budget, native compression, scoped cross-process rebuild and deletion passed:",
            args.mode,
        )


if __name__ == "__main__":
    main()
