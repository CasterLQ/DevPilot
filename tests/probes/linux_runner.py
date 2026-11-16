"""Run probe suite in the isolated Linux network with private mounted credentials."""

import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    credentials = json.loads(Path("/m0-private/connection.json").read_text(encoding="utf-8"))
    for role in ["engine", "control"]:
        os.environ[f"M0_{role.upper()}_DB_URL"] = (
            f"mysql+pymysql://devpilot_{role}:{credentials[role]}"
            f"@mysql:3306/devpilot_m0_{role}?charset=utf8mb4"
        )
    os.environ["FASTEMBED_CACHE_PATH"] = "/m0-model-cache"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    os.environ["OMP_NUM_THREADS"] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/probes", "-q", "-p", "no:cacheprovider"],
        capture_output=True,
        text=True,
    )
    output = result.stdout + result.stderr
    for secret in credentials.values():
        output = output.replace(secret, "[REDACTED]")
    print(output)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
