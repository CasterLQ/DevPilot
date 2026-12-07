"""Start/remove only labelled M5 acceptance containers on the existing isolated network."""

import argparse
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABEL = "devpilot.m5-fixture=true"
NAMES = ("m5-control-a", "m5-control-b", "m5-fixture")


def run(cmd):
    return subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def control(name, port, automatic=False):
    run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "--label",
            LABEL,
            "--network",
            "container:m5-fixture",
            "--memory",
            "640m",
            "--env-file",
            str(ROOT / "deploy/m1/runtime/control.env"),
            "-e",
            "SERVER_PORT=" + str(port),
            "-e",
            "DEVPILOT_GITHUB_WRITER_ENABLED=true",
            "-e",
            "DEVPILOT_GITHUB_WRITER_UNLOCKED=true",
            "-e",
            "DEVPILOT_GITHUB_WRITE_TOKEN=fixture-token-with-no-real-permission",
            "-e",
            "DEVPILOT_GITHUB_WRITE_REPOSITORIES=suite/test",
            "-e",
            "DEVPILOT_GITHUB_FIXTURE=true",
            "-e",
            "DEVPILOT_GITHUB_API_BASE=http://127.0.0.1:39090",
            "-e",
            "DEVPILOT_GOVERNANCE_AUTODISPATCH=" + str(automatic).lower(),
            "-e",
            "DEVPILOT_GOVERNANCE_CLAIM_SECONDS=2",
            os.environ.get("DEVPILOT_ACCEPTANCE_CONTROL_IMAGE", "devpilot-control-plane:m5"),
        ]
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    p.add_argument("--remove", action="store_true")
    p.add_argument("--automatic-b", action="store_true")
    args = p.parse_args()
    if not args.project.startswith("devpilot-m1-"):
        raise ValueError("Choose the isolated project")
    if args.automatic_b:
        if (
            run(
                [
                    "docker",
                    "inspect",
                    "-f",
                    '{{index .Config.Labels "devpilot.m5-fixture"}}',
                    "m5-control-b",
                ]
            )
            != "true"
        ):
            raise ValueError("Unexpected fixture container")
        run(["docker", "rm", "-f", "m5-control-b"])
        control("m5-control-b", 8091, True)
        print("Enabled the isolated B fixture dispatcher")
        return
    for name in NAMES:
        present = subprocess.run(
            ["docker", "inspect", "-f", '{{index .Config.Labels "devpilot.m5-fixture"}}', name],
            capture_output=True,
            text=True,
        )
        if present.returncode == 0:
            if present.stdout.strip() != "true":
                raise ValueError("Unrelated container name: " + name)
            run(["docker", "rm", "-f", name])
    if args.remove:
        print("Removed labelled M5 fixture containers; persisted fixture data retained")
        return
    state = ROOT / "deploy/m1/runtime/m5-fixture"
    state.mkdir(exist_ok=True)
    image = run(["docker", "inspect", "-f", "{{.Config.Image}}", args.project + "-agent-engine-1"])
    run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            "m5-fixture",
            "--label",
            LABEL,
            "--network",
            args.project + "_default",
            "--memory",
            "128m",
            "-p",
            "127.0.0.1:38090:8090",
            "-p",
            "127.0.0.1:38091:8091",
            "-p",
            "127.0.0.1:39090:39090",
            "--user",
            "0:0",
            "-v",
            str(state) + ":/state",
            "-v",
            str(ROOT / "tests/acceptance/m5_github_fixture.py") + ":/fixture.py:ro",
            "--entrypoint",
            "python",
            image,
            "/fixture.py",
        ]
    )
    for name, port in zip(NAMES[:2], (8090, 8091), strict=True):
        control(name, port)
    print("Started labelled loopback M5 fixture and two Java instances (38090/38091)")


if __name__ == "__main__":
    main()
