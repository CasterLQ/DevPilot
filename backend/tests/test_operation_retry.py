"""Only read-only GitHub verification may retry, and only within its fixed bound."""

import httpx
from test_approvals import governed as governed

from devpilot.github_writer import GithubIssueWriter
from devpilot.governance.approvals import ApprovalService
from devpilot.governance.execution import ExecutionStore, ServiceActor


def test_read_retry_is_bounded_while_post_remains_single_attempt(governed):
    settings, _, principals = governed
    approvals = ApprovalService(settings)
    action = approvals.propose(principals["alice"], "source-task", "bounded-read")
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    store = ExecutionStore(settings.db_file)
    actor = ServiceActor("retry-worker")
    claim = store.claim(actor, action["task_id"])
    permit = store.issue_permit(actor, action["action_id"], claim, "test-org/demo")
    calls = []

    def handler(request):
        calls.append(request.method)
        if request.method == "POST":
            return httpx.Response(
                201,
                json={"number": 91, "title": action["payload"]["title"]},
            )
        return httpx.Response(503)

    writer = GithubIssueWriter(
        settings.db_file,
        "test-org/demo",
        "fixture-token",
        fixture=True,
        base_url="http://127.0.0.1:9",
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    assert writer.dispatch(action["action_id"], permit)["state"] == "unknown"
    assert calls == ["POST", "GET", "GET"]
    store.release(actor, action["task_id"], claim)
