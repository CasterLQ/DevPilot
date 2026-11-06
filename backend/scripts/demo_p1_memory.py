"""Isolated cross-process acceptance; live mode explicitly calls the configured model."""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from agno.db.sqlite import SqliteDb

from devpilot.config import ARTIFACTS_DIR, Settings
from devpilot.contracts import TaskScope
from devpilot.memory.store import MemoryStore
from devpilot.workflow import build_workflow


async def child(args):
    kwargs = dict(
        database_url="sqlite:///" + (args.directory / "acceptance.db").as_posix(),
        vector_dir=args.directory / "vectors",
    )
    cfg = (
        Settings(**kwargs)
        if args.provider == "live"
        else Settings(_env_file=None, model_provider="mock", **kwargs)
    )
    if args.provider == "live" and cfg.model_provider == "mock":
        raise ValueError("Live acceptance requires online provider")
    scope = TaskScope(
        user_id="p11-acceptance", project_id="default", session_id="check", task_id="check"
    )
    if args.phase == "write":
        saved = await build_workflow(cfg).arun(
            "我负责 Python 后端，项目使用 FastAPI 和 PostgreSQL，报告使用 Markdown",
            user_id=scope.user_id,
            session_id="capture",
        )
        assert saved.content["route"] == "memory_only"
        result = await build_workflow(cfg).arun(
            "分析仓库重试、日志安全和事务问题", user_id=scope.user_id, session_id="analysis"
        )
        assert len(result.content["issues"]) == 3
        (args.directory / "first-run.txt").write_text(result.run_id)
    else:
        result = await build_workflow(cfg).arun(
            "继续分析上次的项目问题", user_id=scope.user_id, session_id="new-session"
        )
        assert result.content["continuation_of"] == (args.directory / "first-run.txt").read_text()
        assert result.content["markdown"].startswith("## ")
        store = MemoryStore(SqliteDb(db_file=str(cfg.db_file)))
        assert store.list(scope.model_copy(update={"user_id": "other"})) == []
        fmt = next(x for x in store.list(scope) if x.key == "output_format")
        store.delete(scope, fmt.id)
        after = await build_workflow(cfg).arun(
            "继续分析上次的项目问题", user_id=scope.user_id, session_id="after-delete"
        )
        assert fmt.id not in after.content["memory_refs"]
        assert "markdown" not in after.content
        report = {
            "provider": cfg.model_provider,
            "cross_process": True,
            "continuation_verified": True,
            "deletion_verified": True,
            "user_isolation_verified": True,
            "issues": result.content["issues"],
            "session_id": result.session_id,
        }
        (args.directory / "result.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["mock", "live"], default="mock")
    parser.add_argument("--isolated", action="store_true")
    parser.add_argument(
        "--matrix", action="store_true", help="Run the final multi-user/project acceptance matrix"
    )
    parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "p11-demo.json"))
    parser.add_argument("--phase", choices=["write", "read"])
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    if args.matrix:
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("accept_p1_memory.py")),
                "--mode",
                "live" if args.provider == "live" else "offline",
                "--output",
                str(args.output.resolve()),
            ],
            check=True,
        )
        return
    if args.phase:
        asyncio.run(child(args))
        return
    # All writes stay inside a fresh temporary acceptance database, never production data.
    with tempfile.TemporaryDirectory(prefix="devpilot-p11-") as folder:
        directory = Path(folder)
        for phase in ("write", "read"):
            result = subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--provider",
                    args.provider,
                    "--phase",
                    phase,
                    "--directory",
                    folder,
                ],
                capture_output=True,
                timeout=360,
            )
            if result.returncode:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                detail = result.stderr.decode("utf-8", errors="replace")[-8000:]
                if args.provider == "live":
                    key = Settings().model_api_key.get_secret_value()
                    if key:
                        detail = detail.replace(key, "[REDACTED]")
                args.output.with_suffix(".diagnostic.log").write_text(detail, encoding="utf-8")
                raise RuntimeError(f"Acceptance {phase} child failed (exit {result.returncode})")
        content = (directory / "result.json").read_text(encoding="utf-8")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
        print("Cross-process memory, continuation, deletion and isolation passed:", args.provider)


if __name__ == "__main__":
    main()
