import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from test_approvals import governed as governed

from devpilot.governance.approvals import ApprovalService
from devpilot.governance.execution import ExecutionStore


@pytest.mark.parametrize(
    "phase,code,expected_posts", [("before-post", 31, 1), ("after-post", 32, 1)]
)
def test_new_process_recovers_without_repeating_remote_post(
    governed, tmp_path, phase, code, expected_posts
):
    settings, _, principals = governed
    approval = ApprovalService(settings)
    action = approval.propose(principals["alice"], "source-task", phase)
    approval.decide(principals["bob"], action["approval_id"], "approve", 1)
    posts = []
    issues = []

    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            posts.append(payload)
            issue = {
                **payload,
                "number": 71,
                "html_url": "https://github.com/test-org/demo/issues/71",
            }
            issues.append(issue)
            self.send(201, issue)

        def do_GET(self):
            self.send(200, issues[0] if self.path.endswith("/71") else issues)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    worker = Path(__file__).with_name("p2324_worker.py")
    args = [
        sys.executable,
        str(worker),
        "--database",
        str(settings.db_file),
        "--task",
        action["task_id"],
        "--url",
        f"http://127.0.0.1:{server.server_port}",
    ]
    try:
        first = subprocess.run(
            [*args, "--phase", phase, "--output", str(tmp_path / "crash.json")],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            timeout=45,
        )
        assert first.returncode == code, first.stderr.decode(errors="replace")[-1500:]
        operation = ExecutionStore(settings.db_file).operation(action["operation_id"])
        assert operation["state"] == ("prepared" if phase == "before-post" else "dispatching")
        assert len(posts) == (0 if phase == "before-post" else 1)
        fresh = subprocess.run(
            [*args, "--phase", "recover", "--output", str(tmp_path / "recovered.json")],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            timeout=50,
        )
        assert fresh.returncode == 0, fresh.stderr.decode(errors="replace")[-1500:]
        result = json.loads((tmp_path / "recovered.json").read_text(encoding="utf-8"))
        assert result["pid"] != int(first.stdout.decode().strip().splitlines()[-1])
        assert result["status"] == "COMPLETED" and result["outcome"] == "completed"
        assert result["issue_number"] == 71 and result["task_id"] == action["task_id"]
        assert result["native_status"] == "COMPLETED"
        assert len(posts) == expected_posts
        assert (
            ExecutionStore(settings.db_file).operation(action["operation_id"])["state"]
            == "succeeded"
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
