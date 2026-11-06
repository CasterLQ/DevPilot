"""Offline P2.1/P2.2 acceptance with real process termination at storage handoffs."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from devpilot.config import ARTIFACTS_DIR, PROJECT_ROOT

ROOT = Path(__file__).resolve().parents[1]


def scenario(folder, phase):
    from devpilot.auth.service import AuthService
    from devpilot.config import Settings
    from devpilot.governance.approvals import ActionService, ApprovalService

    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        model_api_key="",
        github_token="",
        github_repository="test-org/demo",
        projects_file=None,
        database_url="sqlite:///" + (folder / "accept.db").as_posix(),
        workspace_root=folder / "workspace",
        knowledge_dir=folder / "knowledge",
        vector_dir=folder / "vectors",
    )
    auth = AuthService(cfg.db_file)
    if phase == "setup":
        # Explicit synthetic persisted analysis; not a live model or GitHub report.
        sys.path.insert(0, str(ROOT / "tests"))
        from test_approvals import seed_source

        for name, role in (("alice", "developer"), ("bob", "approver")):
            auth.create_user(name)
            auth.set_roles(name, "default", [role])
        seed_source(cfg)
        principal = auth.authenticate(auth.issue_token("alice"))
        action = ActionService(cfg).propose(principal, "source-task", "process-acceptance")
        (folder / "meta.json").write_text(
            json.dumps({"approval_id": action["approval_id"], "action_id": action["action_id"]}),
            encoding="utf-8",
        )
        return {
            "pid": os.getpid(),
            "native_status": action["native_status"],
            "guard": action["execution_state"],
        }
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    service = ApprovalService(cfg)
    approval_id = meta["approval_id"]
    if phase == "approve-crash":
        principal = auth.authenticate(auth.issue_token("bob"))
        service._activate_guard = lambda *a, **kw: os._exit(31)
        service.decide(principal, approval_id, "approve", 1)
        raise AssertionError("Expected process termination")
    if phase == "reject-crash":
        principal = auth.authenticate(auth.issue_token("bob"))
        service._reject_guard = lambda *a, **kw: os._exit(33)
        service.decide(principal, approval_id, "reject", 1)
        raise AssertionError("Expected process termination")
    if phase == "revoke-crash":
        principal = auth.authenticate(auth.issue_token("alice"))
        service.sink.db.update_approval = lambda *a, **kw: os._exit(32)
        service.revoke(principal, approval_id, service.store.get_guard(approval_id)["version"])
        raise AssertionError("Expected process termination")
    before = {
        "guard": service.store.get_guard(approval_id)["state"],
        "native": service.store.get_approval(approval_id)["status"],
    }
    view = service.repair(approval_id)
    with service.store.connect() as conn:
        operation = conn.execute(
            "SELECT state FROM dp_operations WHERE operation_id=?", (view["operation_id"],)
        ).fetchone()[0]
    return {
        "pid": os.getpid(),
        "before": before,
        "after": {
            "guard": view["execution_state"],
            "native": service.store.get_approval(approval_id)["status"],
        },
        "native_status": view["native_status"],
        "task_completed": view["task_completed"],
        "operation_state": operation,
    }


PHASES = (
    ("setup", 0),
    ("approve-crash", 31),
    ("repair-approved", 0),
    ("revoke-crash", 32),
    ("repair-revoked", 0),
    ("reject-crash", 33),
    ("repair-rejected", 0),
)


def run_acceptance(output):
    from devpilot.observability import redact

    results = {}
    manifest = {
        "status": "running",
        "scope": "P2.1/P2.2 handoffs only",
        "source_mode": "controlled_persisted_fixture",
        "runtime": "real_agno_sqlite_processes",
        "github_writes": 0,
        "writer_implemented": False,
        "scenarios": results,
        "source_hashes": {
            str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"): hashlib.sha256(
                p.read_bytes()
            ).hexdigest()
            for p in sorted([*ROOT.glob("src/devpilot/**/*.py"), Path(__file__), ROOT / "uv.lock"])
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        output.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    save()
    phase = "setup"
    diagnostic = ""
    try:
        with tempfile.TemporaryDirectory(prefix="devpilot-p2122-") as temporary:
            folder = Path(temporary)
            # Rejection has an independent action/database, with the same real kill boundary.
            for name, sequence in (
                ("approval", PHASES[:5]),
                ("rejection", (PHASES[0], *PHASES[5:])),
            ):
                case = folder / name
                case.mkdir()
                for phase, expected in sequence:
                    completed = subprocess.run(
                        [sys.executable, __file__, "--directory", str(case), "--phase", phase],
                        cwd=ROOT,
                        capture_output=True,
                        timeout=90,
                    )
                    diagnostic = (completed.stdout + completed.stderr).decode(
                        "utf-8", errors="replace"
                    )
                    if completed.returncode != expected:
                        raise RuntimeError("Unexpected subprocess exit")
                    key = "setup-rejected" if name == "rejection" and phase == "setup" else phase
                    results[key] = (
                        json.loads((case / (phase + ".json")).read_text(encoding="utf-8"))
                        if expected == 0
                        else {"exit_code": expected, "process_terminated": True}
                    )
                    save()
        phase = "assertions"
        assert results["setup"]["native_status"] == "PAUSED"
        for key, before, after in (
            (
                "repair-approved",
                {"guard": "pending", "native": "approved"},
                {"guard": "ready", "native": "approved"},
            ),
            (
                "repair-revoked",
                {"guard": "revoked", "native": "approved"},
                {"guard": "revoked", "native": "revoked"},
            ),
            (
                "repair-rejected",
                {"guard": "pending", "native": "rejected"},
                {"guard": "rejected", "native": "rejected"},
            ),
        ):
            assert results[key]["before"] == before and results[key]["after"] == after
            assert results[key]["task_completed"] is False
            assert results[key]["operation_state"] == "prepared"
            assert results[key]["native_status"] == "PAUSED"
        pids = [item["pid"] for item in results.values() if "pid" in item]
        assert len(set(pids)) == len(pids) and os.getpid() not in pids
        manifest["status"] = "passed"
    except Exception as exc:
        manifest.update(status="failed", failed_phase=phase, error_type=type(exc).__name__)
        if isinstance(exc, subprocess.TimeoutExpired):
            diagnostic = ((exc.stdout or b"") + (exc.stderr or b"")).decode(
                "utf-8", errors="replace"
            )
        output.with_suffix(".diagnostic.log").write_text(redact(diagnostic), encoding="utf-8")
        raise
    finally:
        save()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ARTIFACTS_DIR / "p2122-offline.json")
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--phase", choices=[name for name, _ in PHASES])
    args = parser.parse_args()
    if args.phase:
        result = scenario(args.directory, args.phase)
        (args.directory / (args.phase + ".json")).write_text(json.dumps(result), encoding="utf-8")
        return
    run_acceptance(args.output)
    print("P2.1/P2.2 offline process acceptance passed:", args.output)


if __name__ == "__main__":
    main()
