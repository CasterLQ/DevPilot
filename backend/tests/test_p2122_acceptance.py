import importlib.util
import json
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("failure", ["timeout", "exit", "invalid_manifest"])
def test_process_gate_preserves_failure_manifest(tmp_path, monkeypatch, failure):
    path = Path(__file__).resolve().parents[1] / "scripts/accept_p2122.py"
    spec = importlib.util.spec_from_file_location("accept_p2122", path)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)

    def run(command, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 90, stderr=b"controlled timeout")
        if failure == "invalid_manifest":
            folder = Path(command[command.index("--directory") + 1])
            phase = command[command.index("--phase") + 1]
            (folder / (phase + ".json")).write_text("not json", encoding="utf-8")
        return subprocess.CompletedProcess(command, 9 if failure == "exit" else 0, b"", b"")

    monkeypatch.setattr(gate.subprocess, "run", run)
    output = tmp_path / "result.json"
    with pytest.raises((subprocess.TimeoutExpired, RuntimeError, ValueError)):
        gate.run_acceptance(output)
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "failed" and result["failed_phase"] == "setup"
    assert output.with_suffix(".diagnostic.log").exists()
