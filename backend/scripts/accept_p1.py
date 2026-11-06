"""One-shot P1 scenario gate. Live is opt-in; every attempt preserves its manifest."""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from devpilot.acceptance import evidence_entry, verify_manifest
from devpilot.config import ARTIFACTS_DIR, PROJECT_ROOT, ROOT, Settings
from devpilot.observability import redact
from devpilot.repository import RepositoryReader


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--repository", default="agno-agi/agno")
    parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "p1-offline.json"))
    args = parser.parse_args()
    cfg = Settings() if args.mode == "live" else Settings(_env_file=None, model_provider="mock")
    if args.mode == "live" and cfg.model_provider == "mock":
        raise ValueError("Live acceptance requires a configured real provider and key")
    RepositoryReader(args.repository)  # Validate a trusted owner/repo before starting children.
    args.output = args.output.resolve()
    execution_id = str(uuid4())
    bundle = args.output.parent / (args.output.stem + "-evidence-" + execution_id)
    bundle.mkdir(parents=True)
    manifest = dict(
        execution_id=execution_id,
        mode=args.mode,
        status="running",
        generated_at=datetime.now(timezone.utc).isoformat(),
        python=platform.python_version(),
        model_id=cfg.model_id if args.mode == "live" else "devpilot-offline-mock",
        versions={
            name: version(name) for name in ("agno", "mcp", "fastembed", "lancedb", "sqlalchemy")
        },
        evidence={},
        component_modes={
            "memory_model": cfg.model_provider,
            "context_model": cfg.model_provider,
            "http_model": cfg.model_provider,
            "repository": "github" if args.mode == "live" else "mock",
            "forced_feedback": "controlled_mock",
            "embedding": "real_local",
            "mcp": "real_stdio",
            "persistence": "real_sqlite",
            "http_sse": "real_localhost",
        },
        source_hashes={
            str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"): hashlib.sha256(
                p.read_bytes()
            ).hexdigest()
            for p in sorted(
                [
                    *ROOT.glob("src/devpilot/**/*.py"),
                    *ROOT.glob("scripts/*.py"),
                    ROOT / "uv.lock",
                    ROOT / "docs/LONG_TERM_GOALS_AND_ACCEPTANCE.md",
                ]
            )
        },
        limitations=[
            "Scenario gate; full pytest/lint/clean-environment results are recorded separately",
            "Forced feedback uses a controlled model even in live mode",
            "Source/artifact hashes are not signed attestations",
            "Local identity, finite GitHub sample, no write approval or interrupted-run recovery",
        ],
    )
    commands = [
        ("memory", "accept_p1_memory.py", ["--mode", args.mode]),
        ("context", "demo_p12_context.py", ["--mode", "live" if args.mode == "live" else "mock"]),
        (
            "http",
            "accept_p15.py",
            ["--mode", "live" if args.mode == "live" else "mock", "--repository", args.repository],
        ),
        ("feedback", "accept_p1_feedback.py", []),
    ]

    def save():
        raw = json.dumps(manifest, ensure_ascii=False, indent=2)
        secrets = (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value())
        assert all(not key or key not in raw for key in secrets)
        args.output.write_text(raw, encoding="utf-8")
        (bundle / "manifest.json").write_text(raw, encoding="utf-8")

    save()
    try:
        for name, script, options in commands:
            path = bundle / (name + ".json")
            print("Running P1 acceptance component:", name, flush=True)
            completed = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / script), *options, "--output", str(path)],
                cwd=ROOT,
                capture_output=True,
                timeout=900,
            )
            if completed.returncode:
                detail = redact(
                    (completed.stdout + completed.stderr).decode("utf-8", errors="replace")[
                        -12000:
                    ],
                    (cfg.model_api_key.get_secret_value(), cfg.github_token.get_secret_value()),
                )
                (bundle / (name + ".runner.log")).write_text(detail, encoding="utf-8")
                manifest["failed_component"] = name
                raise RuntimeError("Acceptance component failed: " + name)
            manifest["evidence"][name] = evidence_entry(path, args.output.parent)
            save()
        manifest["status"] = "passed"
        verify_manifest(manifest, args.output.parent)
        save()
    except Exception:
        manifest["status"] = "failed"
        save()
        raise
    print("P1 scenario acceptance passed:", args.mode, "manifest:", args.output)


if __name__ == "__main__":
    main()
