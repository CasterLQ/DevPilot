"""Deployment-only file secret adapter; no backend behavior is reimplemented."""
import os
import shutil
import sys
from pathlib import Path


def main():
    for name in ("MODEL_API_KEY", "GITHUB_TOKEN", "GITHUB_WRITE_TOKEN"):
        filename = os.environ.get(name + "_FILE")
        if filename:
            os.environ[name] = Path(filename).read_text(encoding="utf-8").strip()
    for name in ("WORKSPACE_ROOT", "KNOWLEDGE_DIR", "VECTOR_DIR", "FASTEMBED_CACHE_PATH"):
        if os.environ.get(name):
            Path(os.environ[name]).mkdir(parents=True, exist_ok=True)
    workspace = Path(os.environ.get("WORKSPACE_ROOT", "/data/workspace"))
    # Seed only an empty workspace when explicitly requested for a Mock demonstration.
    if os.environ.get("SEED_DEMO_WORKSPACE") == "true" and not any(workspace.iterdir()):
        shutil.copyfile("/opt/seed/repo.json", workspace / "repo.json")
    if len(sys.argv) < 2:
        raise SystemExit("A service command is required")
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
