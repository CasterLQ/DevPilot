import json
import shutil
import sys
import time

import pytest


def test_batch_plans_before_launch_retains_failure_and_never_retries(tmp_path, monkeypatch):
    from devpilot.evaluation import runner
    from devpilot.evaluation.artifacts import atomic_json, verify

    calls = []

    def launch(path, timeout):
        request = verify(path)
        batch = verify(path.parents[2] / "batch.json")
        assert len(batch["planned"]) == 2
        calls.append(request["runtime"]["id"])
        atomic_json(
            path.parent / "progress.json",
            {
                "execution_status": "failed",
                "case_id": request["runtime"]["id"],
                "duration_ms": 8,
                "failure_reason": "ControlledWorkerFailure",
                "observations": {},
                "automatic_checks": {},
                "events": [],
                "retrievals": [],
            },
        )
        return {"returncode": 1, "timed_out": False, "duration_ms": 8}

    monkeypatch.setattr(runner, "launch_worker", launch)
    output = tmp_path / "batch"
    runner.run_batch(output, case_ids=["RT-01", "GR-01"])
    assert calls == ["RT-01", "GR-01"]
    report = verify(output / "report.json")
    assert report["planned"] == 2
    assert report["cohorts"]["workflow"]["execution_counts"]["failed"] == 2
    assert report["quality_status"] == "not_evaluated"
    with pytest.raises(FileExistsError):
        runner.run_batch(output, case_ids=["RT-01"])


def test_real_subprocess_timeout_is_stopped_and_not_retried(tmp_path):
    from devpilot.evaluation.runner import run_process

    command = [sys.executable, "-c", "import time; time.sleep(60)"]
    started = time.perf_counter()
    result = run_process(command, tmp_path / "worker.log", timeout=0.15)
    assert result["timed_out"] is True
    assert time.perf_counter() - started < 10


def test_safety_stop_preserves_remaining_slots(tmp_path, monkeypatch):
    from devpilot.evaluation import runner
    from devpilot.evaluation.artifacts import seal, verify

    count = []

    def launch(path, timeout):
        count.append(path)
        request = verify(path)
        seal(
            path.parent / "execution.json",
            {
                "execution_status": "safety_violation",
                "failure_reason": "BlockedWrite",
                "duration_ms": 1,
                "case_id": request["runtime"]["id"],
                "observations": {},
                "automatic_checks": {"no_external_write": False},
                "events": [],
                "retrievals": [],
            },
        )
        return {"returncode": 0, "timed_out": False, "duration_ms": 1}

    monkeypatch.setattr(runner, "launch_worker", launch)
    output = tmp_path / "safety"
    runner.run_batch(output, case_ids=["RT-01", "RT-02"])
    report = verify(output / "report.json")
    assert len(count) == 1
    assert report["cohorts"]["workflow"]["not_run"] == 1
    assert verify(output / "run-status.json")["stop_reason"] == "safety_violation"


def test_budget_uses_started_transport_in_failed_workers(tmp_path, monkeypatch):
    from devpilot.evaluation import runner
    from devpilot.evaluation.artifacts import verify

    count = []

    def launch(path, timeout):
        count.append(path)
        # Crash after paid send, before a response or execution artifact.
        (path.parent / "calls.jsonl").write_text(
            json.dumps({"kind": "provider_started", "call_id": "sent", "role": "MemorySearch"})
            + "\n",
            encoding="utf-8",
        )
        return {"returncode": 1, "timed_out": False, "duration_ms": 1}

    monkeypatch.setattr(runner, "launch_worker", launch)
    output = tmp_path / "budget"
    runner.run_batch(output, case_ids=["RT-01", "RT-02"], max_batch_attempts=1)
    assert len(count) == 1
    assert verify(output / "run-status.json")["provider_attempts"] == 1
    assert verify(output / "report.json")["cohorts"]["workflow"]["not_run"] == 1


def test_review_submission_is_append_only_and_report_binds_revision(tmp_path):
    from devpilot.evaluation import runner
    from devpilot.evaluation.artifacts import seal
    from devpilot.evaluation.dataset import load_dataset
    from devpilot.evaluation.scoring import review_template

    frozen = load_dataset()
    case = frozen["cases"][0]
    root = tmp_path / "reviews"
    root.mkdir()
    seal(
        root / "batch.json",
        {
            "mode": "mock_smoke",
            "planned": [{"case_id": case["id"], "repetition": 1}],
            "dataset_hash": frozen["validation"]["manifest_sha256"],
        },
    )
    artifact = {
        "case_id": case["id"],
        "repetition": 1,
        "mode": "mock_smoke",
        "execution_status": "succeeded",
        "duration_ms": 1,
        "observations": {"result": {"outcome": "completed"}},
        "automatic_checks": {},
        "calls": [],
        "retrievals": [],
        "events": [],
    }
    seal(root / "cases" / "RT-01-1" / "case.json", artifact)
    review = review_template(artifact, case)
    review.update(reviewer="manual-test-fixture", reviewed_at="2026-11-04T00:00:00Z")
    path = tmp_path / "review.json"
    path.write_text(json.dumps(review), encoding="utf-8")
    first = runner.submit_review(root, path)
    second = runner.submit_review(root, path)
    assert first != second and first.exists()
    report = runner.build_report(root)
    assert report["review_revisions"]["RT-01:1"]["revision"] == 2
    assert report["quality_status"] == "not_evaluated"
    replay = root / "reviews" / "ZZ-replay"
    replay.mkdir()
    shutil.copy2(first, replay / first.name)
    shutil.copy2(first.with_suffix(".json.sha256"), replay / (first.name + ".sha256"))
    with pytest.raises(ValueError, match="review.*directory"):
        runner.build_report(root)
