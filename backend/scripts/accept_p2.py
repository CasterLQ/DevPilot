"""P2 phase gate. Fixture/live modes and human approval are explicit and auditable."""

import argparse
import hashlib
import json
import os
import platform
import sys
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p2_offline import run_offline

from devpilot.config import ARTIFACTS_DIR, PROJECT_ROOT, ROOT
from devpilot.observability import redact
from devpilot.repository import RepositoryReader


def validate_approval(preview, action_id, expected_hash, repository):
    if (
        preview["action_id"] != action_id
        or preview["content_hash"] != expected_hash
        or preview["payload"]["repository"] != repository
    ):
        raise ValueError("Approval must bind this repository/action/hash")


def run_acceptance(
    output,
    mode="offline",
    repository="",
    prepare_only=False,
    approve_action="",
    expected_hash="",
    allow_shared_token=False,
):
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    previous_text = None
    previous_error = None
    prepared_path = output.with_suffix(".prepared.json")
    if mode == "live" and approve_action:
        try:
            source = prepared_path if prepared_path.exists() else output
            if source.exists():
                previous_text = source.read_text(encoding="utf-8")
        except Exception as exc:
            previous_error = exc
    execution_id = str(uuid4())
    bundle = output.parent / (output.stem + "-evidence-" + execution_id)
    bundle.mkdir()
    manifest = {
        "execution_id": execution_id,
        "mode": mode,
        "status": "running",
        "bundle": str(bundle),
        "phase": "preflight",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "component_modes": {
            "github": "github_fixture" if mode == "offline" else "real_github",
            "source": "controlled_governance_fixture",
            "model": "not_called",
            "mcp": "real_stdio",
            "http": "real_localhost",
            "database": "real_sqlite",
            "recovery": "real_subprocess",
        },
        "scenarios": {},
    }

    def save():
        raw = json.dumps(manifest, ensure_ascii=False, indent=2)
        atomic_write(output, raw)
        atomic_write(bundle / "manifest.json", raw)

    save()
    try:
        manifest["phase"] = "metadata"
        if previous_error:
            raise previous_error
        manifest["versions"] = {
            name: version(name) for name in ("agno", "mcp", "httpx", "sqlalchemy")
        }
        manifest["source_hashes"] = {
            str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"): hashlib.sha256(
                p.read_bytes()
            ).hexdigest()
            for p in [
                *ROOT.glob("src/devpilot/**/*.py"),
                *ROOT.glob("scripts/p2_*.py"),
                Path(__file__),
                ROOT / "uv.lock",
            ]
        }
        previous = json.loads(previous_text) if previous_text else None
        if previous:
            validate_approval(previous["preview"], approve_action, expected_hash, repository)
            atomic_write(prepared_path, json.dumps(previous, ensure_ascii=False, indent=2))
            for key in (
                "preview",
                "prepared_case",
                "preparation_pid",
                "negative_controls",
                "baseline_issue_ids",
            ):
                if key in previous:
                    manifest[key] = previous[key]
        manifest["phase"] = "preflight"
        save()
        if mode == "offline":
            run_offline(bundle, manifest, save)
        elif mode == "live":
            if not repository:
                raise ValueError("An explicit repository is required")
            RepositoryReader(repository)
            from p2_live import run_live

            run_live(
                output,
                bundle,
                manifest,
                save,
                repository,
                prepare_only,
                approve_action,
                expected_hash,
                previous=previous,
                allow_shared_token=allow_shared_token,
            )
            if manifest["status"] == "awaiting_approval":
                atomic_write(prepared_path, json.dumps(manifest, ensure_ascii=False, indent=2))
        else:
            raise ValueError("Unknown acceptance mode")
    except Exception as exc:
        manifest.update(status="failed", error_type=type(exc).__name__)
        (bundle / "failure.json").write_text(
            json.dumps(
                {
                    "phase": manifest["phase"],
                    "error_type": type(exc).__name__,
                    "detail": redact(str(exc))[:4000],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        raise
    finally:
        save()
    return manifest


def atomic_write(path, raw):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(raw, encoding="utf-8")
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--repository", default="")
    parser.add_argument("--output", type=Path, default=ARTIFACTS_DIR / "p2-offline.json")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--approve-action", default="")
    parser.add_argument("--expected-hash", default="")
    parser.add_argument("--allow-shared-token", action="store_true")
    args = parser.parse_args()
    result = run_acceptance(
        args.output,
        args.mode,
        args.repository,
        args.prepare_only,
        args.approve_action,
        args.expected_hash,
        args.allow_shared_token,
    )
    print("P2 acceptance:", result["status"], "manifest:", args.output)


if __name__ == "__main__":
    main()
