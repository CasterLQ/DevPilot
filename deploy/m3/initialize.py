"""Operator-only resource build and control-plane configuration publication."""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    if not args.project.startswith("devpilot-m1-"):
        raise ValueError("Choose an isolated project")

    def sql(query):
        return subprocess.check_output(
            [
                "docker",
                "exec",
                args.project + "-mysql-1",
                "sh",
                "-c",
                'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql -uroot -N --raw -e "$1"',
                "sh",
                query,
            ],
            text=True,
        ).strip()

    current = int(
        sql(
            "SELECT config_version FROM devpilot_control.project WHERE tenant_id='local' AND project_id='devpilot'"
        )
    )
    version = current + 1
    command = [
        "docker",
        "run",
        "--rm",
        "--network",
        args.project + "_default",
        "--env-file",
        str(ROOT / "deploy/m1/runtime/engine.env"),
        "--memory",
        "2560m",
        "--cpus",
        "2",
        "--user",
        "0",
        "--entrypoint",
        "python",
        "-v",
        args.project + "_m3_resources:/var/lib/devpilot",
        "-v",
        str(ROOT / "deploy/m3/model-cache") + ":/models:ro",
        "-v",
        str(ROOT / "docs/PROJECT_OVERVIEW.md") + ":/input.md:ro",
        "devpilot-agent-engine:m3",
        "-m",
        "devpilot_engine.runtime.resources",
        "--tenant",
        "local",
        "--project",
        "devpilot",
        "--version",
        str(version),
        "--source",
        "/input.md",
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=150)
    metadata = json.loads(result.stdout.splitlines()[-1])
    generation = metadata["knowledge_version"]
    sql(
        f"UPDATE devpilot_control.project SET config_version={version},knowledge_version='{generation}' WHERE tenant_id='local' AND project_id='devpilot'"
    )
    (ROOT / "deploy/m1/runtime/m3-resource.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps(metadata))


if __name__ == "__main__":
    main()
