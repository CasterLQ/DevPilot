"""Exact 16MiB storage/HTTP fixture with scoped cleanup and byte-hash checks."""

import argparse
import hashlib
import json
import subprocess
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

root = Path(__file__).resolve().parents[2]
private = root / "deploy/m1/runtime"
secret = json.loads((private / "credentials.json").read_text())
checks = json.loads((private / "m3-verification.json").read_text())
execution = checks["execution_ids"][3]
artifact = "boundary-" + str(uuid.uuid4())
parser = argparse.ArgumentParser()
parser.add_argument("--project", required=True)
project = parser.parse_args().project
if not project.startswith("devpilot-m1-"):
    raise ValueError("Choose an isolated project")


def sql(query):
    return subprocess.check_output(
        [
            "docker",
            "exec",
            project + "-mysql-1",
            "sh",
            "-c",
            'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql -uroot -N --raw -e "$1"',
            "sh",
            query,
        ],
        text=True,
    ).strip()


task = sql(f"SELECT task_id FROM devpilot_control.analysis_task WHERE execution_id='{execution}'")
prefix = '{"executor_mode":"boundary_fixture","padding":"'
suffix = '"}'
size = 16777216
body = f"CONCAT('{prefix}',REPEAT('x',{size - len(prefix) - len(suffix)}),'{suffix}')"
try:
    sql(
        f"INSERT INTO devpilot_engine.engine_artifact SELECT '{artifact}','{execution}',SHA2({body},256),{body}"
    )
    sql(
        f"INSERT INTO devpilot_control.analysis_report SELECT execution_id,JSON_OBJECT('artifact_id',artifact_id,'sha256',sha256,'size_bytes',{size},'content_type','application/json'),body FROM devpilot_engine.engine_artifact WHERE artifact_id='{artifact}'"
    )
    expected = sql(
        f"SELECT sha256 FROM devpilot_engine.engine_artifact WHERE artifact_id='{artifact}'"
    )
    query = urllib.parse.urlencode(
        {
            "tenant_id": "local",
            "project_id": "devpilot",
            "task_id": task,
            "execution_id": execution,
            "generation": 1,
        }
    )
    requests = [
        (
            "http://127.0.0.1:38081/internal/v1/artifacts/" + artifact + "?" + query,
            secret["internal_token"],
        ),
        ("http://127.0.0.1:38080/api/v1/tasks/" + task + "/report", secret["access_token"]),
    ]
    for url, token in requests:
        with urllib.request.urlopen(
            urllib.request.Request(url, headers={"Authorization": "Bearer " + token}), timeout=10
        ) as response:
            content = response.read(size + 1)
        assert len(content) == size and hashlib.sha256(content).hexdigest() == expected
    result = {"size_bytes": size, "engine_and_control_storage_http_hash_verified": True}
    (private / "m3-capacity.json").write_text(json.dumps(result) + "\n")
    print(json.dumps(result))
finally:
    sql(
        f"DELETE FROM devpilot_control.analysis_report WHERE execution_id='{execution}';DELETE FROM devpilot_engine.engine_artifact WHERE artifact_id='{artifact}'"
    )
