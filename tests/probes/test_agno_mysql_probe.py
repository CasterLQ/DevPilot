"""Real MySQL adapter probes: failures are findings, never silently skipped."""

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from agno.db.base import SessionType
from agno.db.schemas.memory import UserMemory
from agno.run.base import RunStatus
from agno.run.workflow import WorkflowRunOutput
from agno.session.workflow import WorkflowSession
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError


def test_session_run_and_memory_survive_independent_process(mysql_urls):
    from mysql_probe import make_database

    engine_url, _ = mysql_urls
    prefix = "m0_" + uuid4().hex[:12]
    db = make_database(engine_url, prefix)
    session = WorkflowSession(
        session_id="session-" + prefix,
        user_id="tenant-a:user-a",
        workflow_id="m0-workflow",
        session_data={"session_state": {"goal": "审批与恢复\n第二行"}},
        runs=[
            WorkflowRunOutput(
                run_id="run-" + prefix,
                session_id="session-" + prefix,
                workflow_id="m0-workflow",
                user_id="tenant-a:user-a",
                content={"报告": "证据不足\n保留来源"},
                status=RunStatus.completed,
            )
        ],
    )
    saved = db.upsert_session(session)
    assert saved is not None, "Agno must not silently lose session writes"
    # This locked adapter stores runs separately; upsert_session excludes them.
    db.upsert_run(session.runs[0], session_id=session.session_id, user_id=session.user_id)
    db.upsert_user_memory(
        UserMemory(
            memory_id="memory-" + prefix,
            user_id="tenant-a:user-a",
            memory=json.dumps({"preference": "Markdown\n中文"}),
        )
    )
    db.close()
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("mysql_probe.py")), prefix],
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    value = json.loads(result.stdout.splitlines()[-1])
    assert value["goal"] == "审批与恢复\n第二行"
    assert value["run_content"] == {"报告": "证据不足\n保留来源"}
    assert value["memory"] == {"preference": "Markdown\n中文"}
    assert value["reader_pid"] != os.getpid()


def test_memory_update_delete_and_owner_filter(mysql_urls):
    from mysql_probe import make_database

    db = make_database(mysql_urls[0], "m0_" + uuid4().hex[:12])
    memory_id = uuid4().hex
    db.upsert_user_memory(
        UserMemory(memory_id=memory_id, user_id="tenant-a:user-a", memory='{"format": "JSON"}')
    )
    assert db.get_user_memories(user_id="tenant-b:user-a") == []
    db.upsert_user_memory(
        UserMemory(memory_id=memory_id, user_id="tenant-a:user-a", memory='{"format": "Markdown"}')
    )
    records = db.get_user_memories(user_id="tenant-a:user-a")
    assert len(records) == 1 and json.loads(records[0].memory) == {"format": "Markdown"}
    db.delete_user_memory(memory_id, user_id="tenant-a:user-a")
    assert db.get_user_memories(user_id="tenant-a:user-a") == []
    db.close()


def test_accounts_cannot_read_or_write_other_database(mysql_urls):
    engine_url, control_url = mysql_urls
    for url, own, other in [
        (engine_url, "devpilot_m0_engine", "devpilot_m0_control"),
        (control_url, "devpilot_m0_control", "devpilot_m0_engine"),
    ]:
        engine = create_engine(url)
        with engine.begin() as conn:
            conn.execute(text(f"CREATE TABLE IF NOT EXISTS {own}.m0_access_probe (id INT)"))
        for statement in [
            f"SELECT * FROM {other}.m0_access_probe",
            f"CREATE TABLE {other}.m0_forbidden (id INT)",
        ]:
            with pytest.raises(DBAPIError) as caught, engine.connect() as conn:
                conn.execute(text(statement))
            assert caught.value.orig.args[0] in {1044, 1142}, "Expected privilege denial"
        engine.dispose()


def test_snapshot_transaction_rolls_back_and_is_readable_in_new_connection(mysql_urls):
    engine = create_engine(mysql_urls[0])
    snapshot_id = uuid4().hex
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS m0_context_snapshot "
                "(id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64), bundle JSON)"
            )
        )
    with pytest.raises(RuntimeError, match="intentional rollback"):
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO m0_context_snapshot VALUES (:id,'tenant-a',:bundle)"),
                {"id": snapshot_id, "bundle": '{"goal":"必须回滚"}'},
            )
            raise RuntimeError("intentional rollback")
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT COUNT(*) FROM m0_context_snapshot WHERE id=:id"), {"id": snapshot_id}
            ).scalar_one()
            == 0
        )
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO m0_context_snapshot VALUES (:id,'tenant-a',:bundle)"),
            {"id": snapshot_id, "bundle": '{"goal":"持久快照\\n中文"}'},
        )
    engine.dispose()
    with create_engine(mysql_urls[0]).connect() as conn:
        value = conn.execute(
            text("SELECT bundle FROM m0_context_snapshot WHERE id=:id"), {"id": snapshot_id}
        ).scalar_one()
        assert json.loads(value) == {"goal": "持久快照\n中文"}


def test_agno_failure_surface_is_recorded_for_invalid_table_schema(mysql_urls):
    from mysql_probe import make_database

    db = make_database(mysql_urls[0], "m0_" + uuid4().hex[:12])
    with db.db_engine.begin() as conn:
        conn.execute(text(f"CREATE TABLE {db.memory_table_name} (id INT PRIMARY KEY)"))
    memory = UserMemory(memory_id="invalid-schema", user_id="tenant-a:user-a", memory='{"x": 1}')
    # The adapter logs and returns None, despite its Raises docstring.
    assert db.upsert_user_memory(memory) is None
    db.close()


def test_existing_memory_policy_rejects_silent_adapter_write_failure(mysql_urls):
    from devpilot.contracts import MemoryCandidate, TaskScope
    from devpilot.memory.store import MemoryStore

    from mysql_probe import make_database

    db = make_database(mysql_urls[0], "m0_" + uuid4().hex[:12])
    assert (
        db.upsert_user_memory(UserMemory(memory_id="seed", user_id="seed", memory="{}")) is not None
    )
    db.delete_user_memory("seed", user_id="seed")
    with db.db_engine.begin() as conn:
        conn.execute(
            text(
                f"ALTER TABLE {db.memory_table_name} ADD CONSTRAINT {db.memory_table_name}_deny "
                "CHECK (memory_id='never-a-generated-hash')"
            )
        )
    scope = TaskScope(
        user_id="tenant-a:user-a",
        project_id="project-a",
        session_id="m0-session",
        task_id="m0-task",
    )
    candidate = MemoryCandidate(
        kind="user_preference",
        key="output_format",
        value="Markdown",
        scope="user",
        source_type="user_explicit",
        source_ref="m0-source",
        source_quote="报告使用Markdown",
    )
    with pytest.raises(RuntimeError, match="persistence verification failed"):
        MemoryStore(db).upsert(scope, candidate)
    db.close()


def test_native_workflow_persists_run_without_model(mysql_urls):
    from agno.workflow import Step, StepOutput, Workflow

    from mysql_probe import make_database

    prefix = "m0_" + uuid4().hex[:12]
    db = make_database(mysql_urls[0], prefix)

    def report(step_input):
        return StepOutput(content={"outcome": "insufficient_evidence", "task_completed": False})

    workflow = Workflow(
        id="m0-native", db=db, telemetry=False, steps=[Step(name="NoModelReport", executor=report)]
    )
    result = workflow.run("只做持久化预检", user_id="tenant-a:user-a", session_id=prefix)
    db.close()
    reopened = make_database(mysql_urls[0], prefix)
    session = reopened.get_session(
        prefix, session_type=SessionType.WORKFLOW, user_id="tenant-a:user-a"
    )
    assert session is not None and len(session.runs) == 1
    assert session.runs[0].run_id == result.run_id
    assert session.runs[0].content == {"outcome": "insufficient_evidence", "task_completed": False}
    reopened.close()
