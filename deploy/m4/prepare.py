"""One-time ownership migration of the isolated M3 resource volume for the M4 builder."""

import argparse
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("--project", required=True)
args = parser.parse_args()
if not args.project.startswith("devpilot-m1-"):
    raise ValueError("Choose the isolated DevPilot project")
subprocess.run(
    [
        "docker",
        "exec",
        "--user",
        "0",
        args.project + "-resource-worker-1",
        "chown",
        "-R",
        "10001:10001",
        "/var/lib/devpilot",
    ],
    check=True,
)
