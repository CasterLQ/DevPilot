"""Fresh-process memory/user/project/knowledge acceptance with disposable data."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from devpilot.config import Settings
from devpilot.context.manager import ContextManager
from devpilot.contracts import MemoryCandidate, TaskScope
from devpilot.knowledge import ProjectKnowledge
from devpilot.memory.service import MemoryService
from devpilot.observability import TraceSink, redact
from devpilot.workflow import build_workflow


def scope(user="p1-user-a", project="default"):
    return TaskScope(
        user_id=user, project_id=project, session_id="inspection", task_id="inspection"
    )


def config(args):
    options = dict(
        database_url="sqlite:///" + (args.directory / "state.db").as_posix(),
        workspace_root=args.directory / "workspace",
        knowledge_dir=args.directory / "docs",
        vector_dir=args.directory / "vectors",
        projects_file=args.directory / "projects.json",
        github_repository="",
    )
    return (
        Settings(**options)
        if args.mode == "live"
        else Settings(_env_file=None, model_provider="mock", **options)
    )


async def child(args):
    root = args.directory
    if args.phase == "write":
        for relative in ("workspace", "docs", "secondary/workspace", "secondary/docs"):
            (root / relative).mkdir(parents=True)
        (root / "docs/guide.md").write_text(
            "# 项目重试规范\nFastAPI 服务请求超时后最多重试三次，使用有界退避。只读分析须引用本项目文档，不可虚构代码复现结果。",
            encoding="utf-8",
        )
        (root / "secondary/docs/guide.md").write_text(
            "# 项目事务规范\nDjango 服务数据库事务失败必须回滚，及时释放事务资源。",
            encoding="utf-8",
        )
        (root / "projects.json").write_text(
            json.dumps(
                [
                    dict(
                        project_id="secondary",
                        workspace_root="secondary/workspace",
                        knowledge_dir="secondary/docs",
                        vector_dir="secondary/vectors",
                    )
                ]
            ),
            encoding="utf-8",
        )
    cfg = config(args)
    if args.mode == "live" and cfg.model_provider == "mock":
        raise ValueError("Memory live acceptance requires real model")
    service = MemoryService(cfg)
    primary = ProjectKnowledge(cfg.knowledge_dir, cfg.vector_dir, project_id="default")
    secondary = ProjectKnowledge(
        root / "secondary/docs", root / "secondary/vectors", project_id="secondary"
    )
    goal = "只根据项目文档，按我已保存的报告格式偏好解释请求超时后的重试规范，并说明本项目已保存的框架事实。"
    if args.phase == "write":
        assert primary.reindex() == secondary.reindex() == 1
        await service.capture_explicit(scope(), "报告使用 Markdown，项目使用 FastAPI")
        await service.capture_explicit(scope("p1-user-b"), "报告使用 JSON")
        await service.capture_explicit(scope(project="secondary"), "项目使用 Django")
        buckets = {
            "a_default": [r.model_dump() for r in service.store.list(scope())],
            "a_secondary": [r.model_dump() for r in service.store.list(scope(project="secondary"))],
            "b_default": [r.model_dump() for r in service.store.list(scope("p1-user-b"))],
        }
        first = await build_workflow(cfg, primary).arun(
            goal, user_id="p1-user-a", session_id="first"
        )
        assert first.content["task_completed"] and first.content.get("markdown")
        default_hit = primary.search("FastAPI 请求超时重试三次")[0]
        secondary_hit = secondary.search("Django 数据库事务回滚")[0]
        (root / "writer.json").write_text(
            json.dumps(
                dict(
                    writer_pid=os.getpid(),
                    buckets=buckets,
                    first=first.content,
                    knowledge=dict(default=default_hit, secondary_before=secondary_hit),
                ),
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return

    before = json.loads((root / "writer.json").read_text(encoding="utf-8"))
    reader_buckets = {
        name: [r.model_dump() for r in service.store.list(current) if r.kind != "task_episode"]
        for name, current in (
            ("a_default", scope()),
            ("a_secondary", scope(project="secondary")),
            ("b_default", scope("p1-user-b")),
        )
    }
    manager = ContextManager(cfg, service.store)
    snapshots = {}

    async def snapshot(name, report, current):
        context = await manager.rebuild(
            current, report["context_manifest"]["Reviewer"]["snapshot_ref"]
        )
        snapshots[name] = dict(
            user_id=current.user_id,
            project_id=current.project_id,
            snapshot_ref=context.snapshot_ref,
            memory_ids=context.manifest.memory_ids,
            preferences=context.payload["preferences"],
            project_facts=context.payload["project_facts"],
            source_refs=context.protected.evidence_refs,
        )

    await snapshot("first", before["first"], scope())
    continued = await build_workflow(cfg, primary).arun(
        "继续上次任务，只根据项目文档并按我已保存的报告格式偏好解释超时重试规范，说明本项目已保存的框架事实。",
        user_id="p1-user-a",
        session_id="fresh-process",
    )
    assert continued.content["continuation_of"] == before["first"]["task_id"]
    assert continued.content.get("markdown")
    await snapshot("continued", continued.content, scope())
    other = await build_workflow(cfg, primary).arun(
        "只根据项目文档，按我已保存的报告格式偏好解释请求超时后的重试规范。",
        user_id="p1-user-b",
        session_id="opposite-preference",
    )
    assert any(
        p["key"] == "output_format" and p["value"].lower() == "json"
        for p in other.content["applied_preferences"]
    )
    await snapshot("other_user", other.content, scope("p1-user-b"))
    second_project = await build_workflow(cfg, secondary, project_id="secondary").arun(
        "只根据本项目文档，按我已保存的报告格式偏好说明 Django 事务回滚规范与本项目已保存的框架事实。",
        user_id="p1-user-a",
        session_id="fresh-process",
    )
    await snapshot("secondary", second_project.content, scope(project="secondary"))
    fmt = next(r for r in service.store.list(scope()) if r.key == "output_format")
    old = fmt.model_dump()
    updated = service.store.upsert(
        scope(),
        MemoryCandidate(
            kind="user_preference",
            key="output_format",
            value="JSON",
            scope="user",
            source_type="user_explicit",
            source_ref="acceptance-update",
            source_quote="JSON",
        ),
    )
    stale = False
    try:
        await manager.rebuild(
            scope(), continued.content["context_manifest"]["Reviewer"]["snapshot_ref"]
        )
    except ValueError:
        stale = True
    assert stale and updated.version > fmt.version
    after_update = await build_workflow(cfg, primary).arun(
        "继续上次任务，只根据项目文档并按我已保存的报告格式偏好解释超时重试规范，说明本项目已保存的框架事实。",
        user_id="p1-user-a",
        session_id="after-update",
    )
    assert any(
        p["key"] == "output_format" and p["value"] == "JSON"
        for p in after_update.content["applied_preferences"]
    )
    assert "markdown" not in after_update.content
    await snapshot("after_update", after_update.content, scope())
    assert service.store.delete(scope(), updated.id)
    after = await build_workflow(cfg, primary).arun(
        "继续上次任务，只根据项目文档解释超时重试规范和本项目已保存的框架事实；按当前有效偏好输出，没有已保存格式时使用默认结构化结果。",
        user_id="p1-user-a",
        session_id="after-delete",
    )
    assert (
        after.content["task_completed"]
        and fmt.id not in after.content["memory_refs"]
        and "markdown" not in after.content
    )
    await snapshot("after_delete", after.content, scope())
    file = root / "secondary/docs/guide.md"
    file.write_text(
        file.read_text(encoding="utf-8") + "\n更新：显式释放事务资源，版本二。", encoding="utf-8"
    )
    assert secondary.reindex() == 1
    new_hit = secondary.search("Django 数据库事务回滚")[0]
    file.unlink()
    assert secondary.reindex() == 0
    reports = dict(
        first=before["first"],
        continued=continued.content,
        other_user=other.content,
        secondary=second_project.content,
        after_update=after_update.content,
        after_delete=after.content,
    )
    sink = TraceSink(cfg.db_file)
    bindings = {
        name: sink.lookup(
            snapshots[name]["user_id"], snapshots[name]["project_id"], report["task_id"]
        ).model_dump()
        for name, report in reports.items()
    }
    result = dict(
        provider=cfg.model_provider,
        writer_pid=before["writer_pid"],
        reader_pid=os.getpid(),
        buckets=before["buckets"],
        reader_buckets=reader_buckets,
        contexts=snapshots,
        reports=reports,
        bindings=bindings,
        deleted_id=fmt.id,
        remaining_ids=[r.id for r in service.store.list(scope())],
        updates=[old, updated.model_dump()],
        stale_snapshot_rejected=stale,
        knowledge={
            **before["knowledge"],
            "secondary_after": new_hit,
            "deleted_hits": secondary.search("Django 数据库事务回滚"),
        },
    )
    from devpilot.acceptance import validate_memory

    validate_memory(result)
    raw = json.dumps(result, ensure_ascii=False, indent=2)
    assert all(
        not key or key not in raw
        for key in (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value())
    )
    (root / "result.json").write_text(raw, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--phase", choices=["write", "read"], help=argparse.SUPPRESS)
    parser.add_argument("--directory", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.phase:
        try:
            asyncio.run(child(args))
        except Exception:
            # Preserve synthetic scope/selection evidence before the parent removes
            # disposable SDK databases. Never serialize settings or raw messages.
            try:
                cfg = config(args)
                service = MemoryService(cfg)
                state = {"phase": args.phase, "buckets": {}, "runs": []}
                for name, current in (
                    ("a_default", scope()),
                    ("a_secondary", scope(project="secondary")),
                    ("b_default", scope("p1-user-b")),
                ):
                    state["buckets"][name] = [
                        r.model_dump()
                        for r in service.store.list(current)
                        if r.kind != "task_episode"
                    ]
                from agno.db.base import SessionType

                for user in ("p1-user-a", "p1-user-b"):
                    for session in (
                        service.store.manager.db.get_sessions(
                            session_type=SessionType.WORKFLOW, user_id=user
                        )
                        or []
                    ):
                        for run in session.runs or []:
                            state["runs"].append(
                                {
                                    "user_id": user,
                                    "session_id": session.session_id,
                                    "run_id": run.run_id,
                                    "content": run.content,
                                }
                            )
                raw = json.dumps(
                    redact(
                        state,
                        (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()),
                    ),
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.with_suffix(".state.json").write_text(raw, encoding="utf-8")
            except Exception:
                pass  # Preserve the original execution failure if diagnostics also fail.
            raise
        return
    with tempfile.TemporaryDirectory(prefix="devpilot-p1-memory-") as folder:
        for phase in ("write", "read"):
            result = subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--mode",
                    args.mode,
                    "--output",
                    str(args.output.resolve()),
                    "--phase",
                    phase,
                    "--directory",
                    folder,
                ],
                capture_output=True,
                timeout=360,
            )
            if phase == "write" and (Path(folder) / "writer.json").exists():
                cfg = config(argparse.Namespace(directory=Path(folder), mode=args.mode))
                writer = redact(
                    json.loads((Path(folder) / "writer.json").read_text(encoding="utf-8")),
                    (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()),
                )
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.with_suffix(".writer.json").write_text(
                    json.dumps(writer, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            if result.returncode:
                cfg = (
                    Settings()
                    if args.mode == "live"
                    else Settings(_env_file=None, model_provider="mock")
                )
                detail = redact(
                    (result.stdout + result.stderr).decode("utf-8", errors="replace")[-12000:],
                    (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()),
                )
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.with_suffix(".diagnostic.log").write_text(detail, encoding="utf-8")
                raise RuntimeError("Memory acceptance phase failed: " + phase)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            (Path(folder) / "result.json").read_text(encoding="utf-8"), encoding="utf-8"
        )
    print("P1 memory/user/project/knowledge cross-process acceptance passed:", args.mode)


if __name__ == "__main__":
    main()
