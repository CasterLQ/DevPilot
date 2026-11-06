import json
import subprocess
import sys
from copy import deepcopy

import pytest


def test_acceptance_modes_do_not_allow_mock_to_pass_as_live():
    from devpilot.acceptance import check_modes

    check_modes("offline", "mock", "mock", "mock", "mock")
    check_modes("live", "deepseek", "deepseek", "deepseek", "github")
    for modes in (
        ("live", "mock", "deepseek", "deepseek", "github"),
        ("live", "deepseek", "mock", "deepseek", "github"),
        ("live", "deepseek", "deepseek", "deepseek", "mock"),
    ):
        with pytest.raises(ValueError):
            check_modes(*modes)


def test_evidence_files_are_bound_to_hash_and_bundle(tmp_path):
    from devpilot.acceptance import evidence_entry, load_evidence

    file = tmp_path / "memory.json"
    file.write_text('{"verified": true}')
    entry = evidence_entry(file, tmp_path)
    assert load_evidence(entry, tmp_path) == {"verified": True}
    file.write_text('{"verified": false}')
    with pytest.raises(ValueError, match="hash"):
        load_evidence(entry, tmp_path)
    with pytest.raises(ValueError):
        load_evidence({**entry, "path": "../outside.json"}, tmp_path)


def test_memory_artifact_requires_actual_process_scope_and_deletion_evidence():
    from devpilot.acceptance import validate_memory

    with pytest.raises(ValueError):
        validate_memory(
            {"cross_process": True, "deletion_verified": True, "user_isolation_verified": True}
        )


def test_feedback_cannot_be_labeled_as_real_model():
    from devpilot.acceptance import validate_feedback

    with pytest.raises(ValueError):
        validate_feedback({"model_mode": "deepseek", "verdict": "passed"})


@pytest.fixture(scope="module")
def offline_evidence(tmp_path_factory):
    output = tmp_path_factory.mktemp("p1-evidence") / "p1-offline.json"
    result = subprocess.run(
        [sys.executable, "scripts/accept_p1.py", "--mode", "offline", "--output", str(output)],
        capture_output=True,
        timeout=360,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")[-4000:]
    manifest = json.loads(output.read_text(encoding="utf-8"))
    assert manifest["status"] == "passed" and manifest["mode"] == "offline"
    assert set(manifest["evidence"]) == {"memory", "context", "http", "feedback"}
    from devpilot.acceptance import verify_manifest

    verified = verify_manifest(manifest, output.parent)
    return output, manifest, verified


@pytest.mark.integration
def test_full_offline_acceptance_runs_real_local_components(offline_evidence):
    _, manifest, verified = offline_evidence
    assert verified["memory"]["writer_pid"] != verified["memory"]["reader_pid"]
    assert (
        verified["memory"]["reports"]["continued"]["continuation_of"]
        == verified["memory"]["reports"]["first"]["task_id"]
    )
    assert verified["memory"]["reports"]["continued"]["markdown"]
    assert (
        verified["memory"]["bindings"]["secondary"]["session_id"]
        != verified["memory"]["bindings"]["continued"]["session_id"]
    )
    assert verified["memory"]["contexts"]["continued"]["project_facts"] == [
        {"key": "framework", "value": "FastAPI"}
    ]
    assert verified["memory"]["contexts"]["secondary"]["project_facts"] == [
        {"key": "framework", "value": "Django"}
    ]
    updated = verified["memory"]["reports"]["after_update"]
    assert any(
        p["key"] == "output_format" and p["value"] == "JSON" for p in updated["applied_preferences"]
    )
    assert "markdown" not in updated
    assert verified["memory"]["reports"]["after_delete"]["continuation_of"] == updated["task_id"]
    assert "markdown" not in verified["memory"]["reports"]["after_delete"]
    assert (
        verified["context"]["cross_process_rebuild"]
        and verified["context"]["provider_overflow_rejected"]
    )
    assert verified["http"]["actual_http"] and verified["http"]["persistence_verified"]
    feedback = verified["feedback"]["report"]
    assert feedback["outcome"] == "insufficient_evidence" and not feedback["task_completed"]
    assert feedback["review_rounds"] == 2 and feedback["supplemental_rounds"] == 1


@pytest.mark.parametrize("route", ["knowledge", "repository"])
def test_empty_issue_evidence_cannot_pass(offline_evidence, route):
    from devpilot.acceptance import validate_http

    data = deepcopy(offline_evidence[2]["http"])
    data[route]["content"]["issues"][0]["evidence"] = []
    with pytest.raises(ValueError):
        validate_http(data)


def test_foreign_project_references_cannot_pass(offline_evidence):
    from devpilot.acceptance import validate_memory

    data = deepcopy(offline_evidence[2]["memory"])
    foreign = next(r["id"] for r in data["buckets"]["a_secondary"] if r["kind"] == "project_fact")
    for name in ("first", "continued", "after_update", "after_delete"):
        data["reports"][name]["memory_refs"] = [foreign]
        for context in data["reports"][name]["context_manifest"].values():
            context["memory_ids"] = [foreign]
    with pytest.raises(ValueError):
        validate_memory(data)


def test_deleted_json_preference_cannot_hide_in_context(offline_evidence):
    from devpilot.acceptance import validate_memory

    data = deepcopy(offline_evidence[2]["memory"])
    after = data["reports"]["after_delete"]
    after["applied_preferences"] = [{"key": "output_format", "value": "JSON"}]
    after["context_manifest"]["Reviewer"]["memory_ids"].append(data["deleted_id"])
    with pytest.raises(ValueError):
        validate_memory(data)


def test_component_mode_labels_must_match_artifacts(offline_evidence):
    from devpilot.acceptance import verify_manifest

    output, manifest, _ = offline_evidence
    changed = deepcopy(manifest)
    changed["component_modes"]["forced_feedback"] = "deepseek"
    with pytest.raises(ValueError):
        verify_manifest(changed, output.parent)


def test_failed_component_stops_and_preserves_child_diagnostic(tmp_path, monkeypatch):
    import importlib.util
    from types import SimpleNamespace

    spec = importlib.util.spec_from_file_location("accept_p1_under_test", "scripts/accept_p1.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = tmp_path / "failed.json"
    monkeypatch.setattr(sys, "argv", ["accept_p1.py", "--mode", "offline", "--output", str(output)])
    called = []

    def fail(command, **kwargs):
        called.append(command)
        from pathlib import Path

        Path(command[-1]).with_suffix(".diagnostic.log").write_text(
            "original child diagnostic", encoding="utf-8"
        )
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"wrapper failure")

    monkeypatch.setattr(module.subprocess, "run", fail)
    with pytest.raises(RuntimeError):
        module.main()
    manifest = json.loads(output.read_text(encoding="utf-8"))
    assert manifest["status"] == "failed" and manifest["failed_component"] == "memory"
    assert len(called) == 1
    assert (
        next(tmp_path.glob("*/memory.diagnostic.log")).read_text(encoding="utf-8")
        == "original child diagnostic"
    )


def test_feedback_bundle_retains_actual_mcp_discovery(tmp_path):
    output = tmp_path / "feedback.json"
    result = subprocess.run(
        [sys.executable, "scripts/accept_p1_feedback.py", "--output", str(output)],
        capture_output=True,
        timeout=120,
    )
    assert result.returncode == 0
    data = json.loads(output.read_text(encoding="utf-8"))
    assert {"search_project_files", "read_project_file"} <= set(data["mcp"]["discovered"])
    assert data["mcp"]["search"]["matches"] and data["mcp"]["read"]["content"]
    assert data["mcp"]["denied"]["error"] == "access_denied"
