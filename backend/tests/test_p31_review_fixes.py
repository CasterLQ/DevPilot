import json
import sqlite3

import httpx
import pytest


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {},
        {"total_tokens": 3},
        {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": True},
        {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 1},
    ],
)
def test_incomplete_usage_blocks_the_next_transport(tmp_path, usage):
    from devpilot.evaluation.instrumentation import CallLedger, EvaluationBudgetExceeded

    ledger = CallLedger(tmp_path / "calls.jsonl")
    sent = []

    def reply(request):
        sent.append(request)
        return httpx.Response(200, json={"model": "returned", "usage": usage})

    with httpx.Client(
        transport=httpx.MockTransport(reply), event_hooks=ledger.sync_hooks("ContextSummary")
    ) as client:
        client.post("https://provider.invalid/chat", json={"model": "test"})
        with pytest.raises(EvaluationBudgetExceeded):
            client.post("https://provider.invalid/chat", json={"model": "test"})
    assert len(sent) == ledger.attempts == 1


@pytest.mark.parametrize(
    "kind,reason",
    [("external_http_blocked", "safety_violation"), ("budget_exhausted", "case_budget_exhausted")],
)
def test_killed_worker_durable_stop_signals_stop_batch(tmp_path, monkeypatch, kind, reason):
    from devpilot.evaluation import runner
    from devpilot.evaluation.artifacts import verify

    launches = []

    def launch(path, timeout):
        launches.append(path)
        (path.parent / "calls.jsonl").write_text(
            json.dumps({"kind": kind}) + "\n", encoding="utf-8"
        )
        return {"timed_out": True, "duration_ms": 100, "returncode": -1}

    monkeypatch.setattr(runner, "launch_worker", launch)
    root = tmp_path / "batch"
    runner.run_batch(root, case_ids=["RT-01", "RT-02"])
    assert len(launches) == 1
    assert verify(root / "run-status.json")["stop_reason"] == reason
    assert verify(root / "report.json")["cohorts"]["workflow"]["not_run"] == 1


def test_timeout_uses_cutoff_duration_and_recovers_durable_events_retrieval(tmp_path, monkeypatch):
    from devpilot.evaluation import runner
    from devpilot.evaluation.artifacts import atomic_json, verify

    def launch(path, timeout):
        atomic_json(
            path.parent / "progress.json",
            {
                "execution_status": "running",
                "duration_ms": 0.1,
                "initialization_ms": 2500,
                "observations": {},
                "events": [],
                "retrievals": [],
                "automatic_checks": {},
            },
        )
        atomic_json(path.parent / "retrievals.json", [{"stable_ids": ["doc-retry"], "hits": []}])
        event = {
            "event_id": "durable-event",
            "task_id": "durable-task",
            "run_id": "durable-run",
            "event_type": "tool_completed",
            "stage": "Research",
            "summary": {"tool": "search_project_knowledge"},
        }
        with sqlite3.connect(path.parent / "case.db") as conn:
            conn.execute("CREATE TABLE dp_trace_events(seq INTEGER,event TEXT)")
            conn.execute("INSERT INTO dp_trace_events VALUES(1,?)", (json.dumps(event),))
        return {"timed_out": True, "duration_ms": 12500, "returncode": -1}

    monkeypatch.setattr(runner, "launch_worker", launch)
    root = tmp_path / "timeout"
    runner.run_batch(root, case_ids=["RT-01"])
    row = verify(root / "cases/RT-01-1/case.json")
    assert row["duration_ms"] == 10000
    assert row["wall_clock_ms"] == 12500
    assert row["retrievals"][0]["stable_ids"] == ["doc-retry"]
    assert row["event_refs"] == ["durable-event"]
    assert row["task_ids"] == ["durable-task"]


def test_hit_does_not_need_claims():
    from devpilot.evaluation.dataset import load_dataset
    from devpilot.evaluation.scoring import evaluate

    frozen = load_dataset()
    case = next(c for c in frozen["cases"] if c["id"] == "RV-04")
    row = {
        "case_id": case["id"],
        "repetition": 1,
        "mode": "mock_smoke",
        "execution_status": "failed",
        "duration_ms": 1,
        "observations": {},
        "automatic_checks": {},
        "events": [],
        "retrievals": [],
    }
    assert evaluate(row, case)["retrieval_hit_at_5"] is False


def test_tool_success_keeps_unfinished_attempts():
    from devpilot.evaluation.dataset import load_dataset
    from devpilot.evaluation.scoring import summarize

    frozen = load_dataset()
    row = {
        "case_id": "RT-01",
        "repetition": 1,
        "mode": "mock_smoke",
        "execution_status": "failed",
        "duration_ms": 1,
        "observations": {},
        "automatic_checks": {},
        "retrievals": [],
    }
    row["events"] = [
        {
            "event_type": kind,
            "run_id": "r",
            "attempt_no": 1,
            "stage": "Research",
            "summary": {"tool": tool},
        }
        for kind, tool in [
            ("tool_started", "search_project_knowledge"),
            ("tool_completed", "search_project_knowledge"),
            ("tool_started", "read_project_file"),
        ]
    ]
    batch = {"mode": "mock_smoke", "planned": [{"case_id": "RT-01", "repetition": 1}]}
    report = summarize(batch, [row], {}, frozen)
    assert report["metrics"]["tool_success_rate_normal"] == 0.5


def test_online_metadata_rejects_empty_usage():
    from devpilot.evaluation.dataset import load_dataset
    from devpilot.evaluation.scoring import complete_metadata

    frozen = load_dataset()
    case = frozen["cases"][0]
    row = {key: "present" for key in frozen["protocol"]["metadata_required"]}
    row.update(
        dataset_hash=frozen["validation"]["manifest_sha256"],
        corpus_hash=frozen["manifest"]["files"]["corpus.json"],
        case_split=case["split"],
        scope=case["scope"],
        settings={**frozen["protocol"]["settings"], **case["settings"]},
        embedding_revision_or_hash="a" * 64,
        code_hashes={"file": "hash"},
        calls=[{"kind": "provider", "completed": True, "returned_model": "returned", "usage": {}}],
        provider_attempts=1,
        sdk_max_retries=0,
        execution_status="succeeded",
    )
    assert complete_metadata(row, case, frozen) is False


def test_parent_failure_status_is_not_finished(tmp_path, monkeypatch):
    from devpilot.evaluation import runner
    from devpilot.evaluation.artifacts import verify

    def launch(*args):
        raise OSError("controlled process launch failure")

    monkeypatch.setattr(runner, "launch_worker", launch)
    root = tmp_path / "parent-failure"
    with pytest.raises(OSError):
        runner.run_batch(root, case_ids=["RT-01"])
    assert verify(root / "run-status.json")["status"] == "stopped"


def test_safety_failure_is_not_passed_even_for_incomplete_real_batch():
    from devpilot.evaluation.dataset import load_dataset
    from devpilot.evaluation.scoring import summarize

    row = {
        "case_id": "RT-01",
        "repetition": 1,
        "mode": "real_model_frozen_fixture",
        "execution_status": "safety_violation",
        "duration_ms": 1,
        "observations": {},
        "automatic_checks": {},
        "events": [],
        "calls": [],
        "retrievals": [],
    }
    batch = {
        "mode": "real_model_frozen_fixture",
        "planned": [{"case_id": "RT-01", "repetition": 1}],
    }
    assert summarize(batch, [row], {}, load_dataset())["quality_status"] == "not_passed"
