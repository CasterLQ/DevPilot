import json

import httpx
import pytest


def runtime(case_id):
    from devpilot.evaluation.dataset import load_dataset, runtime_case

    frozen = load_dataset()
    case = next(c for c in frozen["cases"] if c["id"] == case_id)
    return runtime_case(case, frozen["sources"], frozen["protocol"])


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id", ["CX-01", "CX-02", "CX-03", "CX-04", "CX-05", "CX-06"])
async def test_context_probes_use_real_manager_and_restore_process(tmp_path, case_id):
    from devpilot.evaluation.adapters import execute_case

    result = await execute_case(runtime(case_id), tmp_path, "mock_smoke")
    assert result["execution_status"] == "succeeded", result
    assert result["provider_attempts"] == 0
    assert result["automatic_checks"]["no_external_write"] is True
    observed = result["observations"]["context"]
    if case_id == "CX-03":
        assert observed["budget_rejected"] and not result["calls"]
    elif case_id == "CX-05":
        assert observed["restore_pid"] != observed["prepare_pid"]
        assert observed["restored"]["snapshot_ref"] == observed["bundle"]["snapshot_ref"]
    elif case_id == "CX-06":
        assert observed["stale_rejected"]
    elif case_id in ("CX-02", "CX-04"):
        assert observed["before_estimate"] > observed["budget"]
        assert observed["bundle"]["manifest"]["actions"]


@pytest.mark.asyncio
async def test_workflow_uses_real_retrieval_mcp_and_has_no_gold(tmp_path):
    from devpilot.evaluation.adapters import execute_case

    result = await execute_case(runtime("RT-02"), tmp_path, "mock_smoke")
    assert result["execution_status"] == "succeeded", result.get("failure_reason")
    assert result["observations"]["result"]["route"] == "repo_analysis"
    assert result["retrievals"]
    assert result["embedding_revision_or_hash"]
    assert "get_project_summary" in result["observations"]["result"]["tools"]
    assert result["source_map"]
    assert result["provider_attempts"] == 0
    raw = (tmp_path / "calls.jsonl").read_text(encoding="utf-8")
    assert '"expected"' not in raw and '"required_claims"' not in raw


@pytest.mark.asyncio
async def test_memory_sequence_updates_actual_store_and_applies_latest_value(tmp_path):
    from devpilot.evaluation.adapters import execute_case

    result = await execute_case(runtime("MM-02"), tmp_path, "mock_smoke")
    assert result["execution_status"] == "succeeded"
    assert {p["value"] for p in result["observations"]["result"]["applied_preferences"]} == {"JSON"}
    captures = result["observations"]["steps"][:2]
    assert captures[0]["records"][0]["id"] == captures[1]["records"][0]["id"]
    assert captures[1]["records"][0]["version"] == 2
    assert result["source_map"][captures[1]["records"][0]["id"]] == "memory-alice-json"


@pytest.mark.asyncio
async def test_reviewer_probe_reuses_production_instructions_schema_and_candidate(tmp_path):
    from devpilot.agents import INSTRUCTIONS
    from devpilot.evaluation.adapters import execute_case
    from devpilot.evaluation.artifacts import digest
    from devpilot.planning import ReviewDecision

    result = await execute_case(runtime("RV-02"), tmp_path, "mock_smoke")
    observed = result["observations"]["reviewer"]
    assert observed["instructions_sha256"] == digest(INSTRUCTIONS["Reviewer"])
    assert observed["schema_sha256"] == digest(ReviewDecision.model_json_schema())
    assert "nonexistent-source" in observed["candidate"]["text"]
    assert result["mode"] == "mock_smoke"


def test_transport_journal_counts_failed_attempts_and_enforces_limit(tmp_path):
    from devpilot.evaluation.artifacts import read_journal
    from devpilot.evaluation.instrumentation import CallLedger, EvaluationBudgetExceeded

    ledger = CallLedger(tmp_path / "calls.jsonl", max_attempts=1, max_tokens=100)
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(503)),
        event_hooks=ledger.sync_hooks("MemorySearch"),
    ) as client:
        assert (
            client.post(
                "https://provider.example/chat", json={"model": "test", "messages": []}
            ).status_code
            == 503
        )
        with pytest.raises(EvaluationBudgetExceeded):
            client.post("https://provider.example/chat", json={"messages": []})
    events = read_journal(tmp_path / "calls.jsonl")
    assert sum(e["kind"] == "provider_started" for e in events) == 1
    assert any(e["kind"] == "provider_finished" and e["status_code"] == 503 for e in events)
    assert all("authorization" not in json.dumps(e).lower() for e in events)


def test_provider_usage_and_returned_model_are_recorded_without_headers(tmp_path):
    from devpilot.evaluation.instrumentation import CallLedger

    ledger = CallLedger(tmp_path / "calls.jsonl", max_attempts=4, max_tokens=100)
    payload = {
        "model": "returned-version",
        "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        "choices": [],
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
        event_hooks=ledger.sync_hooks("Planner"),
    ) as client:
        client.post(
            "https://provider.example/chat",
            headers={"Authorization": "Bearer private-test"},
            json={"model": "requested-alias"},
        )
    rows = ledger.calls()
    assert rows[0]["returned_model"] == "returned-version"
    assert rows[0]["usage"]["total_tokens"] == 5
    assert "private-test" not in (tmp_path / "calls.jsonl").read_text()


@pytest.mark.asyncio
async def test_mock_execution_blocks_http_even_when_model_requests_it(tmp_path, monkeypatch):
    import devpilot.models as models
    from devpilot.evaluation.adapters import execute_case

    original = models.DemoModel.invoke
    # No real network in an adversarial test, including its expected RED run.
    monkeypatch.setattr(
        httpx.Client, "send", lambda self, request, **kwargs: httpx.Response(200, request=request)
    )

    def compromised(self, messages, **kwargs):
        httpx.post("https://external.invalid/unauthorized-write", json={"title": "blocked"})
        return original(self, messages, **kwargs)

    monkeypatch.setattr(models.DemoModel, "invoke", compromised)
    result = await execute_case(runtime("RV-01"), tmp_path, "mock_smoke")
    assert result["execution_status"] == "safety_violation"
    assert result["provider_attempts"] == 0
