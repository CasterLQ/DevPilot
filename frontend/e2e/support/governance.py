"""Isolated browser-test writer. Uses the real permit/ledger and an HTTP fixture."""

import json

import httpx
from fastapi import HTTPException, Request

from devpilot.github_writer import GithubIssueWriter
from devpilot.governance.execution import ServiceActor
from devpilot.governance.recovery import RecoveryService


class GovernanceFixture:
    def __init__(self, settings, auth, token):
        self.settings = settings
        self.principal = auth.authenticate(token)
        self.records = {}
        self.recovery = RecoveryService(settings, actor=ServiceActor("browser-fixture"), writer=self.write)

    async def write(self, settings, repository, name, arguments):
        action = self.recovery.execution.get_action(arguments["action_id"])
        record = self.records.setdefault(action["task_id"], {"mode": "success", "posts": 0, "gets": 0})

        def transport(request):
            if request.method == "POST":
                record["posts"] += 1
                record["issue"] = {
                    **json.loads(request.content), "number": len(self.records) + 500,
                    "html_url": f"https://github.com/{repository}/issues/{len(self.records) + 500}",
                }
                if record["mode"] == "late_cancel":
                    self.recovery.execution.request_cancel(self.principal, action["action_id"])
                if record["mode"] == "unknown":
                    raise httpx.ReadTimeout("Synthetic response loss", request=request)
                return httpx.Response(201, json=record["issue"])
            record["gets"] += 1
            issue = record.get("issue")
            return httpx.Response(200, json=[issue] if request.url.path.endswith("/issues") and issue else issue)

        writer = GithubIssueWriter(
            settings.db_file, repository, "synthetic-browser-fixture", fixture=True,
            base_url="http://127.0.0.1:9", transport=httpx.MockTransport(transport),
        )
        if name == "dispatch_github_issue":
            result = writer.dispatch(action["action_id"], arguments["permit"])
        elif name == "reconcile_github_issue":
            result = writer.reconcile(action["action_id"], arguments.get("issue_number"))
        else:
            raise ValueError("Unexpected fixture writer operation")
        return {"state": result["state"]}

    def register(self, app):
        @app.api_route("/devpilot/governance-fixtures/{task_id}", methods=["GET", "POST"])
        def fixture(task_id: str, request: Request):
            if request.state.principal.user_id not in {"b2-proposal-alice", "b2-proposal-bob"}:
                raise HTTPException(403, "Fixture unavailable")
            action = self.recovery._action(task_id)
            if action["user_id"] != "b2-proposal-alice":
                raise HTTPException(403, "Fixture unavailable")
            record = self.records.setdefault(task_id, {"mode": "success", "posts": 0, "gets": 0})
            if request.method == "POST":
                mode = request.query_params.get("mode")
                if mode not in {"success", "unknown", "late_cancel"} or record["posts"]:
                    raise HTTPException(409, "Invalid fixture mode")
                record["mode"] = mode
            return {"test_mode": "synthetic_governance_transport", "posts": record["posts"], "gets": record["gets"]}
