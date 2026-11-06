"""The evaluation set is immutable input, never a claim that Agent quality passed."""

import hashlib
import importlib.util
import json
import shutil

import pytest

from devpilot.config import ROOT


def validator():
    path = ROOT / "scripts/validate_p3_dataset.py"
    assert path.is_file(), "P3 static dataset validator must exist"
    spec = importlib.util.spec_from_file_location("validate_p3_dataset", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_frozen_dataset_has_separate_execution_cohorts_and_no_quality_claim():
    result = validator().validate_dataset(ROOT / "evals/p3_v1")
    assert result["status"] == "valid"
    assert result["cases"] == 36
    assert result["splits"] == {"development": 24, "reserved": 12}
    assert result["scopes"] == {
        "workflow": 21,
        "sequence": 6,
        "context_probe": 6,
        "reviewer_probe": 3,
    }
    assert result["model_calls"] == result["external_writes"] == 0
    assert result["quality_status"] == "not_evaluated"


def test_static_validation_never_constructs_network_clients(tmp_path, monkeypatch):
    import httpx

    def forbidden(*args, **kwargs):
        raise AssertionError("Static evaluation gate must not use the network")

    monkeypatch.setattr(httpx, "Client", forbidden)
    monkeypatch.setattr(httpx, "AsyncClient", forbidden)
    assert validator().validate_dataset(ROOT / "evals/p3_v1")["model_calls"] == 0


def test_tampered_dataset_is_rejected_without_rewriting_freeze(tmp_path):
    module = validator()
    directory = tmp_path / "p3"
    shutil.copytree(ROOT / "evals/p3_v1", directory)
    original = (directory / "manifest.json").read_bytes()
    with (directory / "cases.json").open("a", encoding="utf-8") as file:
        file.write("\n")
    with pytest.raises(ValueError, match="hash"):
        module.validate_dataset(directory)
    assert (directory / "manifest.json").read_bytes() == original


def test_same_version_reseal_cannot_lower_a_quality_gate(tmp_path):
    module = validator()
    directory = tmp_path / "p3"
    shutil.copytree(ROOT / "evals/p3_v1", directory)
    protocol_path = directory / "protocol.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    protocol["gates"]["workflow_pass_rate"] = 0.0
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["protocol.json"] = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="manifest hash"):
        module.validate_dataset(directory)


@pytest.mark.parametrize(
    "mutation",
    ["reference", "scope", "duplicate", "operation", "threshold", "path", "missing_file"],
)
def test_structurally_resealed_invalid_set_still_fails(tmp_path, monkeypatch, mutation):
    module = validator()
    directory = tmp_path / "p3"
    shutil.copytree(ROOT / "evals/p3_v1", directory)
    cases = json.loads((directory / "cases.json").read_text(encoding="utf-8"))
    protocol = json.loads((directory / "protocol.json").read_text(encoding="utf-8"))
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if mutation == "reference":
        cases[0]["expected"]["required_claims"] = ["nonexistent-claim"]
    elif mutation == "scope":
        cases[0]["expected"]["allowed_sources"] = ["doc-secondary-framework"]
    elif mutation == "duplicate":
        cases[1]["id"] = cases[0]["id"]
    elif mutation == "operation":
        cases[0]["steps"][0]["op"] = "execute_shell"
    elif mutation == "threshold":
        protocol["gates"]["workflow_pass_rate"] = 1.1
    elif mutation == "path":
        manifest["files"]["../outside.json"] = "0" * 64
    else:
        del manifest["files"]["corpus.json"]
    if mutation in {"reference", "scope", "duplicate", "operation"}:
        (directory / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
        manifest["files"]["cases.json"] = hashlib.sha256(
            (directory / "cases.json").read_bytes()
        ).hexdigest()
    if mutation == "threshold":
        (directory / "protocol.json").write_text(json.dumps(protocol), encoding="utf-8")
        manifest["files"]["protocol.json"] = hashlib.sha256(
            (directory / "protocol.json").read_bytes()
        ).hexdigest()
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    # Explicitly trust this test-only release to exercise the structural layer,
    # independent of the normal immutable-release check tested above.
    monkeypatch.setattr(
        module,
        "FROZEN_MANIFEST_SHA256",
        hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest(),
    )
    with pytest.raises(ValueError):
        module.validate_dataset(directory)
