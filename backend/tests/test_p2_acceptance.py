"""Acceptance gate contracts: fresh attempts, retained failures and explicit live approval."""

import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest


def gate_module():
    path = Path(__file__).resolve().parents[1] / "scripts/accept_p2.py"
    assert path.exists(), "P2 acceptance CLI must exist"
    spec = importlib.util.spec_from_file_location("accept_p2", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_acceptance_failure_replaces_stale_success_and_retains_diagnostics(tmp_path, monkeypatch):
    gate = gate_module()
    output = tmp_path / "p2.json"
    output.write_text('{"status":"passed","old":true}', encoding="utf-8")

    def fail(*args, **kwargs):
        raise TimeoutError("controlled child timeout")

    monkeypatch.setattr(gate, "run_offline", fail)
    with pytest.raises(TimeoutError):
        gate.run_acceptance(output)
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "failed" and "old" not in result
    assert result["error_type"] == "TimeoutError"
    assert Path(result["bundle"]).joinpath("manifest.json").exists()
    assert Path(result["bundle"]).joinpath("failure.json").exists()


def test_live_requires_repository_and_specific_approval_before_execution(tmp_path):
    gate = gate_module()
    with pytest.raises(ValueError, match="repository"):
        gate.run_acceptance(tmp_path / "live.json", mode="live")
    result = json.loads((tmp_path / "live.json").read_text(encoding="utf-8"))
    assert result["status"] == "failed" and result["mode"] == "live"


def test_approval_binding_rejects_other_action_or_modified_preview():
    gate = gate_module()
    preview = {"action_id": "a", "content_hash": "frozen", "payload": {"repository": "o/r"}}
    with pytest.raises(ValueError):
        gate.validate_approval(preview, "other", "frozen", "o/r")
    with pytest.raises(ValueError):
        gate.validate_approval(preview, "a", "modified", "o/r")
    with pytest.raises(ValueError):
        gate.validate_approval(preview, "a", "frozen", "other/repo")
    assert gate.validate_approval(preview, "a", "frozen", "o/r") is None


def test_initialization_failure_cannot_leave_stale_passed_manifest(tmp_path, monkeypatch):
    gate = gate_module()
    output = tmp_path / "p2.json"
    output.write_text('{"status":"passed"}', encoding="utf-8")

    def fail(name):
        raise RuntimeError("version collection failed")

    monkeypatch.setattr(gate, "version", fail)
    with pytest.raises(RuntimeError):
        gate.run_acceptance(output)
    data = json.loads(output.read_text())
    assert data["status"] == "failed" and data["phase"] == "metadata"


def test_invalid_previous_live_manifest_is_a_recorded_failure(tmp_path):
    gate = gate_module()
    output = tmp_path / "live.json"
    output.write_text("not json", encoding="utf-8")
    with pytest.raises(ValueError):
        gate.run_acceptance(
            output, mode="live", repository="o/r", approve_action="a", expected_hash="hash"
        )
    assert json.loads(output.read_text())["status"] == "failed"


def test_live_prepared_binding_survives_failed_preflight_and_retry(tmp_path, monkeypatch):
    gate = gate_module()
    import p2_live

    output = tmp_path / "live.json"
    prepared = {
        "mode": "live",
        "status": "awaiting_approval",
        "preview": {"action_id": "a", "content_hash": "hash", "payload": {"repository": "o/r"}},
        "prepared_case": str(tmp_path / "state"),
        "preparation_pid": 123,
        "negative_controls": [],
    }
    output.write_text(json.dumps(prepared), encoding="utf-8")
    seen = []

    def failed(*args, previous=None, **kwargs):
        seen.append(previous)
        raise TimeoutError("preflight failed")

    monkeypatch.setattr(p2_live, "run_live", failed)
    for _ in range(2):
        with pytest.raises(TimeoutError):
            gate.run_acceptance(
                output, mode="live", repository="o/r", approve_action="a", expected_hash="hash"
            )
    assert seen[0]["preview"] == seen[1]["preview"] == prepared["preview"]
    assert json.loads(output.read_text())["status"] == "failed"


def test_owned_fixture_stops_after_supervisor_is_terminated(tmp_path):
    gate_module()
    import httpx
    import p2_offline

    ready = tmp_path / "supervisor.json"
    source = (
        "import sys,time,json; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
        "from p2_offline import server; root=Path(sys.argv[2]); "
        "ctx=server(root,'fixture'); proc,url=ctx.__enter__(); "
        "(root/'supervisor.json.tmp').write_text(json.dumps({'pid':proc.pid,'url':url})); "
        "(root/'supervisor.json.tmp').replace(root/'supervisor.json'); time.sleep(120)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", source, str(p2_offline.SCRIPTS), str(tmp_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    data = None
    try:
        deadline = time.monotonic() + 20
        while not ready.exists():
            assert process.poll() is None
            assert time.monotonic() < deadline
            time.sleep(0.03)
        data = json.loads(ready.read_text())
        assert httpx.get(data["url"] + "/_stats", timeout=2).status_code == 200
        process.kill()
        process.wait(timeout=10)
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            try:
                httpx.get(data["url"] + "/_stats", timeout=0.3)
            except httpx.HTTPError:
                break
            time.sleep(0.03)
        else:
            pytest.fail("Fixture survived supervisor termination")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if data and sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(data["pid"]), "/T", "/F"], capture_output=True, timeout=10
            )


def test_owned_short_process_can_shutdown_without_buffered_stdin_lock():
    gate_module()
    from p2_lifecycle import OwnedProcess
    from p2_offline import SCRIPTS, stop

    source = "import sys; sys.path.insert(0,sys.argv[1]); from p2_lifecycle import watch_owner; watch_owner(); print('finished')"
    process = OwnedProcess(
        [sys.executable, "-c", source, str(SCRIPTS)], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        stdout, stderr = process.communicate(timeout=12)
        assert process.returncode == 0, stderr.decode(errors="replace")
        assert stdout.strip() == b"finished"
    finally:
        stop(process)


def test_owner_watch_does_not_block_native_library_initialization():
    gate_module()
    from p2_lifecycle import OwnedProcess
    from p2_offline import SCRIPTS, stop

    source = "import sys; sys.path.insert(0,sys.argv[1]); from p2_lifecycle import watch_owner; watch_owner(); import numpy; print('ready')"
    process = OwnedProcess(
        [sys.executable, "-c", source, str(SCRIPTS)], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        stdout, stderr = process.communicate(timeout=8)
        assert process.returncode == 0, stderr.decode(errors="replace")
        assert stdout.strip() == b"ready"
    finally:
        stop(process)
