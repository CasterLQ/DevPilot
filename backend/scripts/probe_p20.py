"""Offline P2.0 compatibility diagnostics; never writes the user's database."""

import argparse
import asyncio
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from devpilot.config import ARTIFACTS_DIR

ROOT = Path(__file__).resolve().parents[1]


def run_checked(command, output, stage, timeout):
    from devpilot.observability import redact

    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        parts = (error.stdout or b"", error.stderr or b"")
        reason = "timed out"
    else:
        if result.returncode == 0:
            return result
        parts = (result.stdout or b"", result.stderr or b"")
        reason = "failed with exit code " + str(result.returncode)
    detail = "\n".join(
        p.decode("utf-8", errors="replace") if isinstance(p, bytes) else p for p in parts
    )
    diagnostic = redact(stage + " " + reason + "\n" + detail)
    output.with_suffix(".diagnostic.log").write_text(diagnostic, encoding="utf-8")
    output.write_text(
        json.dumps(
            {
                "status": "failed",
                "stage": stage,
                "reason": reason,
                "diagnostic_file": output.with_suffix(".diagnostic.log").name,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    raise RuntimeError("P2.0 " + stage + " " + reason)


def table_hashes(path):
    with sqlite3.connect(path) as conn:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {
            name: sorted(
                hashlib.sha256(repr(tuple(row)).encode()).hexdigest()
                for row in conn.execute('SELECT * FROM "' + name.replace('"', '""') + '"')
            )
            for name in names
            if name != "agno_schema_versions"
        }


async def child(folder, backup):
    from agno.db.base import SessionType
    from agno.db.sqlite import SqliteDb
    from fastapi.testclient import TestClient

    from devpilot.config import Settings
    from devpilot.main import create_app
    from devpilot.observability import TraceSink
    from devpilot.workflow import UserScopedWorkflow

    sys.path.insert(0, str(ROOT / "tests"))
    from p20_native_worker import build, counts

    folder = Path(folder)
    database = folder / "legacy.db"
    with sqlite3.connect("file:" + backup.as_posix() + "?mode=ro", uri=True) as source:
        with sqlite3.connect(database) as target:
            source.backup(target)
    before = table_hashes(database)
    sessions = SqliteDb(db_file=str(database)).get_sessions(session_type=SessionType.WORKFLOW)
    assert sessions and sum(len(s.runs or []) for s in sessions)
    for name in ("workspace", "knowledge", "vectors"):
        (folder / name).mkdir()
    settings = Settings(
        _env_file=None,
        model_provider="mock",
        model_api_key="",
        github_token="",
        github_repository="",
        projects_file=None,
        database_url="sqlite:///" + database.as_posix(),
        workspace_root=folder / "workspace",
        knowledge_dir=folder / "knowledge",
        vector_dir=folder / "vectors",
    )
    # This is a compatibility probe, not the future P2 production schema/migrator.
    for _ in range(2):
        with TestClient(create_app(settings)) as client:
            assert client.get("/health").status_code == 200
        with sqlite3.connect(database) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS dp_p20_migration_probe "
                "(session_id TEXT PRIMARY KEY, native_run_count INTEGER NOT NULL)"
            )
            conn.executemany(
                "INSERT OR IGNORE INTO dp_p20_migration_probe VALUES (?,?)",
                [(s.session_id, len(s.runs or [])) for s in sessions],
            )
    after = table_hashes(database)
    assert all(after[name] == hashes for name, hashes in before.items())
    reread = SqliteDb(db_file=str(database)).get_sessions(session_type=SessionType.WORKFLOW)
    assert len(reread) == len(sessions)
    assert sum(len(s.runs or []) for s in reread) == sum(len(s.runs or []) for s in sessions)
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT count(*) FROM dp_p20_migration_probe").fetchone()[0] == len(
            sessions
        )

    wrapper_path = folder / "wrapper.db"
    workflow = build(wrapper_path, cls=UserScopedWorkflow)
    workflow.project_id = "default"
    workflow.scope_service = None
    workflow.history_service = None
    workflow.trace_sink = TraceSink(wrapper_path)
    bound = []
    error = None
    try:
        await workflow.arun(
            "synthetic", user_id="probe-alice", session_id="probe-session", _on_bound=bound.append
        )
    except Exception as exc:
        error = type(exc).__name__
    view = workflow.trace_sink.result(bound[0])
    native = await workflow.aget_run_output(run_id=bound[0].task_id, session_id=bound[0].session_id)
    assert native.is_paused and counts(wrapper_path) == {"prepare": 1}
    # A measured incompatibility is an output, not a silently xfailed gate.
    compatibility = {
        "native_status": getattr(native.status, "value", native.status),
        "business_status": view["status"],
        "business_task_completed": view["task_completed"],
        "terminal_events": [
            e["event_type"]
            for e in view["events"]
            if e["event_type"] in {"task_completed", "task_failed"}
        ],
        "wrapper_error_type": error,
        "pause_integration_ready": view["status"] == "PAUSED"
        and not any(e["event_type"] in {"task_completed", "task_failed"} for e in view["events"]),
        "protected_calls": counts(wrapper_path).get("execute", 0),
    }
    result = {
        "status": "diagnosed",
        "pid": os.getpid(),
        "mode": "offline_isolated",
        "legacy": {
            "status": "passed",
            "workflow_sessions": len(sessions),
            "native_runs": sum(len(s.runs or []) for s in sessions),
            "old_tables_checked": len(before),
            "old_rows_preserved": sum(map(len, before.values())),
            "additive_probe_repeated": 2,
            "original_database_written": False,
            "scope": "Current backup and additive-table mechanism, not final P2 schema migration",
        },
        "p1_wrapper": compatibility,
    }
    (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ARTIFACTS_DIR / "p20-preflight.json")
    parser.add_argument(
        "--backup", type=Path, default=ARTIFACTS_DIR / "p20-backup/state-before-p20.db"
    )
    parser.add_argument("--child", type=Path)
    args = parser.parse_args()
    if args.child:
        asyncio.run(child(args.child, args.backup.resolve()))
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="devpilot-p20-") as folder:
        run_checked(
            [sys.executable, __file__, "--child", folder, "--backup", str(args.backup.resolve())],
            args.output,
            "compatibility",
            timeout=120,
        )
        result = json.loads((Path(folder) / "result.json").read_text(encoding="utf-8"))
        result["parent_pid"] = os.getpid()
        assert result["parent_pid"] != result["pid"]
        native = {}
        worker = ROOT / "tests/p20_native_worker.py"
        for decision in ("approve", "reject", "expire"):
            database = Path(folder) / (decision + ".db")
            outputs = []
            modes = ["start-expired" if decision == "expire" else "start", decision]
            if decision == "approve":
                modes.append("replay")
            for index, mode in enumerate(modes):
                output = Path(folder) / (decision + str(index) + ".json")
                run_checked(
                    [
                        sys.executable,
                        str(worker),
                        mode,
                        "--database",
                        str(database),
                        "--output",
                        str(output),
                    ],
                    args.output,
                    "native " + mode,
                    timeout=40,
                )
                outputs.append(json.loads(output.read_text(encoding="utf-8")))
            assert outputs[0]["pid"] != outputs[1]["pid"]
            assert outputs[0]["is_paused"] and outputs[0]["counts"] == {"prepare": 1}
            if decision == "approve":
                assert outputs[1]["status"] == "COMPLETED"
                assert outputs[1]["counts"] == {"prepare": 1, "execute": 1, "finalize": 1}
                assert outputs[2]["replay_rejected"]
                assert outputs[2]["counts"] == outputs[1]["counts"]
            else:
                assert outputs[1]["status"] == "CANCELLED" and outputs[1]["counts"] == {
                    "prepare": 1
                }
            native[decision] = outputs
        result["native_process_scenarios"] = native
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("P2.0 isolated diagnostics recorded:", args.output)


if __name__ == "__main__":
    main()
