"""Offline native-runtime fixtures; all 'execution' is a temporary SQLite marker."""

import argparse
import asyncio
import json
import os
import sqlite3
from pathlib import Path

from agno.db.sqlite import SqliteDb
from agno.workflow import Step, StepInput, StepOutput, Workflow
from agno.workflow.types import HumanReview, OnReject, OnTimeout


def record(path, stage):
    with sqlite3.connect(path, timeout=30) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS probe_calls(stage TEXT NOT NULL)")
        conn.execute("INSERT INTO probe_calls VALUES (?)", (stage,))


def counts(path):
    with sqlite3.connect(path, timeout=30) as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='probe_calls'"
        ).fetchone()
        return (
            dict(conn.execute("SELECT stage,count(*) FROM probe_calls GROUP BY stage"))
            if exists
            else {}
        )


def build(path, cls=Workflow, timeout=60):
    def prepare(step_input: StepInput) -> StepOutput:
        record(path, "prepare")
        return StepOutput(content={"draft": "synthetic issue", "task_completed": False})

    def execute(step_input: StepInput) -> StepOutput:
        record(path, "execute")
        return StepOutput(content={"synthetic_execution": True, "task_completed": True})

    def finalize(step_input: StepInput) -> StepOutput:
        record(path, "finalize")
        return StepOutput(content=step_input.previous_step_content)

    return cls(
        id="p20-native-contract",
        db=SqliteDb(db_file=str(path)),
        steps=[
            Step(name="Prepare", executor=prepare),
            Step(
                name="Protected",
                executor=execute,
                human_review=HumanReview(
                    requires_confirmation=True,
                    on_reject=OnReject.cancel,
                    timeout=timeout,
                    on_timeout=OnTimeout.cancel,
                ),
            ),
            Step(name="Finalize", executor=finalize),
        ],
        telemetry=False,
    )


async def probe(mode, path):
    workflow = build(path, timeout=0 if mode == "start-expired" else 60)
    if mode in {"start", "start-expired"}:
        output = await workflow.arun(
            "synthetic task", user_id="p20-alice", session_id="p20-session", run_id="p20-run"
        )
    else:
        output = await workflow.aget_run_output(run_id="p20-run", session_id="p20-session")
        if mode == "replay":
            try:
                await workflow.acontinue_run(run_id="p20-run", session_id="p20-session")
            except ValueError:
                return {"pid": os.getpid(), "replay_rejected": True, "counts": counts(path)}
            raise AssertionError("A completed stored run was continued")
        requirement = output.step_requirements[-1]
        if mode == "approve":
            requirement.confirm()
        elif mode == "reject":
            requirement.reject()
        output = await workflow.acontinue_run(
            run_id=output.run_id,
            session_id=output.session_id,
            step_requirements=output.step_requirements,
        )
    return {
        "pid": os.getpid(),
        "run_id": output.run_id,
        "session_id": output.session_id,
        "status": output.status.value,
        "is_paused": output.is_paused,
        "counts": counts(path),
    }


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode", choices=["start", "start-expired", "approve", "reject", "expire", "replay", "cas"]
    )
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--decision", default="approved")
    parser.add_argument("--ready", type=Path)
    parser.add_argument("--release", type=Path)
    args = parser.parse_args()
    if args.mode == "cas":
        db = SqliteDb(db_file=str(args.database))
        args.ready.write_text("ready", encoding="utf-8")
        async with asyncio.timeout(20):
            while not args.release.exists():
                await asyncio.sleep(0.01)
        updated = db.update_approval(
            "p20-approval",
            expected_status="pending",
            status=args.decision,
            resolved_by=args.decision,
        )
        result = {"pid": os.getpid(), "won": updated is not None, "decision": args.decision}
    else:
        result = await probe(args.mode, args.database)
    args.output.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
