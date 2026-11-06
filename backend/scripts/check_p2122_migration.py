"""Check additive auth/governance migrations on a temporary backup copy only."""

import argparse
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from agno.db.base import SessionType

from devpilot.auth.service import AuthService
from devpilot.config import ARTIFACTS_DIR
from devpilot.governance.execution import ExecutionStore
from devpilot.governance.store import GovernanceStore
from devpilot.observability import TraceSink


def snapshot(conn):
    tables = [
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        if not row[0].startswith("sqlite_")
    ]
    return {
        table: sorted(
            repr(tuple(row))
            for row in conn.execute('SELECT * FROM "' + table.replace('"', '""') + '"')
        )
        for table in tables
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--backup", type=Path, default=(ARTIFACTS_DIR / "p2122-backup/state-before-p2122.db")
    )
    parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "p2122-migration.json"))
    args = parser.parse_args()
    original_hash = hashlib.sha256(args.backup.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="devpilot-p2122-migration-") as temporary:
        copy = Path(temporary) / "copy.db"
        with closing(
            sqlite3.connect(args.backup.resolve().as_uri() + "?mode=ro", uri=True)
        ) as source:
            with closing(sqlite3.connect(copy)) as target:
                source.backup(target)
        with closing(sqlite3.connect(copy)) as conn:
            before = snapshot(conn)
        for _ in range(2):
            AuthService(copy)
            GovernanceStore(copy)
            ExecutionStore(copy)
            sink = TraceSink(copy)
            sink.db.db_engine.dispose()
        with closing(sqlite3.connect(copy)) as conn:
            after = snapshot(conn)
            assert all(after[name] == rows for name, rows in before.items())
            count = conn.execute("SELECT COUNT(*) FROM dp_tasks").fetchone()[0]
            mapped = conn.execute("SELECT COUNT(*) FROM dp_task_runs").fetchone()[0]
            assert mapped >= count
            sessions = conn.execute("SELECT session_id,user_id FROM agno_sessions").fetchall()
        runs = 0
        for session_id, user_id in sessions:
            session = sink.db.get_session(
                session_id, session_type=SessionType.WORKFLOW, user_id=user_id
            )
            assert session is not None
            runs += len(session.runs or [])
        sink.db.db_engine.dispose()
        auth = AuthService(copy)
        auth.create_user("migration-probe")
        auth.set_roles("migration-probe", "default", ["developer"])
        token = auth.issue_token("migration-probe")
        assert auth.authenticate(token).user_id == "migration-probe"
        with closing(sqlite3.connect(copy)) as conn:
            assert token not in "\n".join(conn.iterdump())
    assert hashlib.sha256(args.backup.read_bytes()).hexdigest() == original_hash
    result = {
        "status": "passed",
        "mode": "temporary_backup_copy",
        "migration_passes": 2,
        "old_tables": len(before),
        "old_rows": sum(map(len, before.values())),
        "sessions_read": len(sessions),
        "runs_read": runs,
        "tasks": count,
        "bindings": mapped,
        "old_rows_unchanged": True,
        "backup_unchanged": True,
        "raw_probe_token_persisted": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
