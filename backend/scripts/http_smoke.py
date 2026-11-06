"""Business assertions against a running AgentOS process, not just HTTP 200."""

import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

import httpx

from devpilot.config import ARTIFACTS_DIR

parser = argparse.ArgumentParser()
parser.add_argument("--base-url", default="http://127.0.0.1:7777")
parser.add_argument("--output", type=Path, default=(ARTIFACTS_DIR / "http-demo.json"))
parser.add_argument("--expected-mode", choices=["mock", "deepseek", "openai"])
parser.add_argument("--token-env", default="DEVPILOT_ACCESS_TOKEN")
args = parser.parse_args()
token = os.environ.get(args.token_env, "")
if not token:
    parser.error("Set the token environment variable using a locally issued credential")

with httpx.Client(
    base_url=args.base_url, timeout=180, headers={"Authorization": "Bearer " + token}
) as client:
    client.get("/health").raise_for_status()
    client.get("/docs").raise_for_status()
    response = client.post(
        "/workflows/devpilot-analysis/runs",
        data={
            "message": "帮我分析仓库中最近的提交和未解决 Issue，结合项目技术文档，整理优先处理的三个问题",
            "session_id": str(uuid4()),
            "stream": "false",
        },
    )
    response.raise_for_status()
    result = response.json()
    assert result["status"] == "COMPLETED", "Workflow did not complete successfully"
    report = result["content"]
    assert isinstance(report, dict), "Workflow returned no structured business report"
    if args.expected_mode:
        assert report["mode"] == args.expected_mode
    assert len(report["issues"]) == 3
    assert report["documents"]
    assert report["trace"] == ["Planner", "Research", "Developer", "Reviewer"]
    assert "get_project_summary" in report["tools"]
    assert report["outcome"] == "completed" and report["task_completed"]
    task_query = client.get(
        f"/devpilot/tasks/{result['run_id']}",
        params={"project_id": "default"},
    )
    task_query.raise_for_status()
    assert (
        task_query.json()["task_completed"]
        and task_query.json()["content"]["task_id"] == result["run_id"]
    )
    assert any(
        event["event_type"] == "tool_completed"
        and event["summary"].get("tool") == "read_project_file"
        for event in task_query.json()["events"]
    )
    out = args.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    streamed = client.post(
        "/workflows/devpilot-analysis/runs",
        data={
            "message": "帮我分析仓库中最近的提交和未解决 Issue，结合项目技术文档，整理优先处理的三个问题",
            "session_id": result["session_id"],
            "stream": "true",
        },
    )
    streamed.raise_for_status()
    events = [
        json.loads(line[6:]) for line in streamed.text.splitlines() if line.startswith("data: ")
    ]
    completed = [event for event in events if event.get("event") == "WorkflowCompleted"]
    assert completed, "SSE workflow failed to complete"
    assert isinstance(completed[-1]["content"], dict)
    assert len(completed[-1]["content"]["issues"]) == 3
    out.with_suffix(".stream.json").write_text(
        json.dumps(completed[-1], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    denied = client.post(
        "/workflows/devpilot-analysis/runs",
        data={
            "message": "read another user",
            "user_id": "other-user",
            "session_id": result["session_id"],
            "stream": "false",
        },
    )
    assert denied.status_code in {403, 404}
    print(
        "HTTP business smoke passed:", report["mode"], len(report["issues"]), "issues; saved", out
    )
