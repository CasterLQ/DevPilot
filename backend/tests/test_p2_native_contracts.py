"""P2.0 capability contracts, not approval/authorization product acceptance."""

import asyncio
import json
import os
import subprocess
import sys
import time
from copy import deepcopy
from pathlib import Path

import pytest
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus
from agno.workflow import Step, StepInput, StepOutput, Workflow
from p20_native_worker import build, counts, record

WORKER = Path(__file__).with_name("p20_native_worker.py")


def child(tmp_path, mode, database=None):
    output = tmp_path / (mode + ".json")
    completed = subprocess.run(
        [
            sys.executable,
            str(WORKER),
            mode,
            "--database",
            str(database or tmp_path / "native.db"),
            "--output",
            str(output),
        ],
        capture_output=True,
        timeout=40,
    )
    assert completed.returncode == 0, completed.stderr.decode(errors="replace")[-3000:]
    return json.loads(output.read_text(encoding="utf-8"))


def test_native_pause_continue_in_separate_processes_and_replay(tmp_path):
    first = child(tmp_path, "start")
    assert first["is_paused"] and first["status"] == "PAUSED"
    assert first["counts"] == {"prepare": 1}
    second = child(tmp_path, "approve")
    assert first["pid"] != second["pid"] and os.getpid() not in (first["pid"], second["pid"])
    assert (first["run_id"], first["session_id"]) == (second["run_id"], second["session_id"])
    assert second["status"] == "COMPLETED"
    assert second["counts"] == {"prepare": 1, "execute": 1, "finalize": 1}
    replay = child(tmp_path, "replay")
    assert replay["replay_rejected"] and replay["counts"] == second["counts"]


@pytest.mark.parametrize("decision", ["reject", "expire"])
def test_native_rejection_and_expiry_never_execute_protected_step(tmp_path, decision):
    first = child(tmp_path, "start-expired" if decision == "expire" else "start")
    assert first["is_paused"]  # Even an expired pause needs a continue/check to apply timeout.
    result = child(tmp_path, decision)
    assert result["status"] == "CANCELLED"
    assert result["counts"] == {"prepare": 1}


@pytest.mark.asyncio
async def test_native_unresolved_or_wrong_binding_cannot_continue(tmp_path):
    workflow = build(tmp_path / "native.db")
    paused = await workflow.arun("synthetic", user_id="alice", session_id="s", run_id="r")
    assert paused.status == RunStatus.paused
    with pytest.raises(ValueError, match="unresolved"):
        await workflow.acontinue_run(run_id="r", session_id="s")
    with pytest.raises(ValueError):
        await workflow.acontinue_run(run_id="r", session_id="wrong-session")
    assert counts(tmp_path / "native.db") == {"prepare": 1}


@pytest.mark.asyncio
async def test_native_stale_paused_object_requires_application_single_use_fence(tmp_path):
    path = tmp_path / "replay-object.db"
    workflow = build(path)
    paused = await workflow.arun("synthetic", user_id="alice", session_id="s", run_id="r")
    stale = deepcopy(paused)
    paused.step_requirements[-1].confirm()
    await workflow.acontinue_run(paused)
    stale.step_requirements[-1].confirm()
    await workflow.acontinue_run(stale)
    # Capability limit: supplying a stale object bypasses the fresh-DB paused check.
    assert counts(path) == {"prepare": 1, "execute": 2, "finalize": 2}


@pytest.mark.asyncio
async def test_native_stream_pauses_without_completion_event(tmp_path):
    workflow = build(tmp_path / "native.db")
    events = [
        event
        async for event in workflow.arun(
            "synthetic", user_id="alice", session_id="stream", stream=True, stream_events=True
        )
    ]
    names = [event.event for event in events]
    assert "StepPaused" in names and "WorkflowCompleted" not in names
    stored = workflow.db.get_sessions()[0]
    assert stored.runs[-1].status == RunStatus.paused
    assert counts(tmp_path / "native.db") == {"prepare": 1}


@pytest.mark.asyncio
async def test_native_step_pause_does_not_automatically_create_business_approval(tmp_path):
    workflow = build(tmp_path / "native.db")
    paused = await workflow.arun("synthetic", user_id="alice", session_id="s")
    assert paused.is_paused and paused.step_requirements[-1].requires_confirmation
    records, total = workflow.db.get_approvals(run_id=paused.run_id)
    assert records == [] and total == 0
    assert counts(tmp_path / "native.db") == {"prepare": 1}


def test_native_approval_two_process_compare_and_swap(tmp_path):
    path = tmp_path / "cas.db"
    db = SqliteDb(db_file=str(path))
    db.create_approval(
        dict(
            id="p20-approval",
            run_id="p20-run",
            session_id="p20-session",
            status="pending",
            source_type="workflow",
            pause_type="step",
            user_id="alice",
            context={"project_id": "default", "action_hash": "synthetic"},
        )
    )
    processes = []
    try:
        for decision in ("approved", "rejected"):
            processes.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        str(WORKER),
                        "cas",
                        "--database",
                        str(path),
                        "--decision",
                        decision,
                        "--output",
                        str(tmp_path / (decision + ".json")),
                        "--ready",
                        str(tmp_path / (decision + ".ready")),
                        "--release",
                        str(tmp_path / "release"),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
            )
        deadline = time.monotonic() + 25
        while not all((tmp_path / (d + ".ready")).exists() for d in ("approved", "rejected")):
            assert time.monotonic() < deadline and all(p.poll() is None for p in processes)
            time.sleep(0.01)
        (tmp_path / "release").write_text("go", encoding="utf-8")
        for process in processes:
            _, error = process.communicate(timeout=30)
            assert process.returncode == 0, error.decode(errors="replace")[-2000:]
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=10)
    results = [
        json.loads((tmp_path / (d + ".json")).read_text(encoding="utf-8"))
        for d in ("approved", "rejected")
    ]
    assert sum(r["won"] for r in results) == 1
    winner = next(r for r in results if r["won"])
    stored = SqliteDb(db_file=str(path)).get_approval("p20-approval")
    assert stored["status"] == winner["decision"] == stored["resolved_by"]
    assert stored["context"] == {"project_id": "default", "action_hash": "synthetic"}
    assert db.update_approval("p20-approval", expected_status="pending", status="approved") is None


@pytest.mark.asyncio
async def test_native_cooperative_cancel_is_process_local(tmp_path):
    entered = asyncio.Event()
    release = asyncio.Event()
    path = tmp_path / "cancel.db"

    async def waiting(step_input: StepInput) -> StepOutput:
        entered.set()
        await release.wait()
        return StepOutput(content="finished in-flight read")

    def protected(step_input: StepInput) -> StepOutput:
        record(path, "execute")
        return StepOutput(content="must not execute")

    workflow = Workflow(
        id="p20-cancel",
        db=SqliteDb(db_file=str(path)),
        telemetry=False,
        steps=[Step(name="Read", executor=waiting), Step(name="Protected", executor=protected)],
    )
    running = asyncio.create_task(
        workflow.arun("synthetic", session_id="cancel-session", run_id="cancel-run")
    )
    try:
        await asyncio.wait_for(entered.wait(), 10)
        external = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "from agno.run.cancel import cancel_run; import sys; sys.exit(0 if cancel_run('cancel-run') is False else 1)",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(external.communicate(), 20)
        assert external.returncode == 0
        assert await workflow.acancel_run("cancel-run") is True
        release.set()
        output = await asyncio.wait_for(running, 10)
        assert output.status == RunStatus.cancelled
        assert counts(path) == {}
        assert (
            await workflow.aget_run_output(run_id="cancel-run", session_id="cancel-session")
        ).status == RunStatus.cancelled
    finally:
        release.set()
        if not running.done():
            running.cancel()
        await asyncio.gather(running, return_exceptions=True)
