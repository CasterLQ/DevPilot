import importlib.util
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest


def test_preflight_failure_preserves_sanitized_child_diagnostic(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("p20_probe", "scripts/probe_p20.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = tmp_path / "probe.json"
    monkeypatch.setattr(sys, "argv", ["probe_p20.py", "--output", str(output)])
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=1,
            stdout=b"synthetic child failure",
            stderr=b"password=synthetic-sensitive-value",
        ),
    )
    with pytest.raises(RuntimeError):
        module.main()
    diagnostic = output.with_suffix(".diagnostic.log").read_text(encoding="utf-8")
    assert "synthetic child failure" in diagnostic
    assert "synthetic-sensitive-value" not in diagnostic
    assert "REDACTED" in diagnostic
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "failed"


@pytest.mark.parametrize("failure", ["native_error", "compatibility_timeout", "native_timeout"])
def test_all_probe_child_failures_preserve_diagnostics(tmp_path, monkeypatch, failure):
    spec = importlib.util.spec_from_file_location("p20_probe_failure", "scripts/probe_p20.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = tmp_path / "failed.json"
    monkeypatch.setattr(sys, "argv", ["probe_p20.py", "--output", str(output)])

    def run(command, **kwargs):
        compatibility = "--child" in command
        if compatibility and failure != "compatibility_timeout":
            folder = module.Path(command[command.index("--child") + 1])
            (folder / "result.json").write_text(json.dumps({"pid": -1}), encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if failure.endswith("timeout"):
            raise subprocess.TimeoutExpired(
                command, 1, output=b"worker timed out", stderr=b"token=synthetic-sensitive-value"
            )
        return SimpleNamespace(
            returncode=1, stdout=b"worker crashed", stderr=b"token=synthetic-sensitive-value"
        )

    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises((RuntimeError, subprocess.TimeoutExpired)):
        module.main()
    diagnostic = output.with_suffix(".diagnostic.log").read_text(encoding="utf-8")
    assert "worker" in diagnostic
    assert "synthetic-sensitive-value" not in diagnostic
    assert "REDACTED" in diagnostic
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "failed"


def test_failed_probe_invalidates_previous_success_result(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("p20_probe_stale", "scripts/probe_p20.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = tmp_path / "probe.json"
    output.write_text(json.dumps({"status": "diagnosed", "old_success": True}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["probe_p20.py", "--output", str(output)])
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=1, stdout=b"synthetic failure", stderr=b""),
    )
    with pytest.raises(RuntimeError):
        module.main()
    current = json.loads(output.read_text(encoding="utf-8"))
    assert current["status"] == "failed" and current["stage"] == "compatibility"
    assert "old_success" not in current
    assert current["diagnostic_file"] == output.with_suffix(".diagnostic.log").name
