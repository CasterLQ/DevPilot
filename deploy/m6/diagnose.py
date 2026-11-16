"""Host-operator read-only queue totals. No DLQ body inspection or replay."""

import argparse
import json
import subprocess

p = argparse.ArgumentParser()
p.add_argument("--project", required=True)
args = p.parse_args()
if not args.project.startswith("devpilot-m1-"):
    raise ValueError("Choose the isolated DevPilot project")
result = subprocess.run(
    [
        "docker",
        "exec",
        args.project + "-rabbitmq-1",
        "rabbitmqctl",
        "-q",
        "list_queues",
        "-p",
        "devpilot",
        "name",
        "messages_ready",
        "messages_unacknowledged",
        "--formatter=json",
    ],
    capture_output=True,
    text=True,
    check=True,
    timeout=20,
)
print(
    json.dumps({"scope": "host_operator_global_vhost_totals", "queues": json.loads(result.stdout)})
)
