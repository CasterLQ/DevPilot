import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Barrier, Thread

import httpx
import pytest
from test_approvals import governed as governed

from devpilot.github_writer import GithubIssueWriter
from devpilot.governance.approvals import ApprovalService
from devpilot.governance.contracts import ConflictError
from devpilot.governance.execution import ExecutionStore, ServiceActor


def approved(governed, key="writer"):
    settings, auth, principals = governed
    approvals = ApprovalService(settings)
    action = approvals.propose(principals["alice"], "source-task", key)
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    return settings, auth, principals, action


def permit(settings, action):
    store = ExecutionStore(settings.db_file)
    actor = ServiceActor("worker-one")
    claim = store.claim(actor, action["task_id"])
    assert claim
    token = store.issue_permit(actor, action["action_id"], claim, "test-org/demo")
    return store, actor, claim, token


def issue(action, number=17):
    return {
        "number": number,
        "title": action["payload"]["title"],
        "body": action["payload"]["body"],
        "html_url": f"https://github.com/test-org/demo/issues/{number}",
    }


def test_direct_forgery_and_sequential_replay_never_send_twice(governed):
    settings, _, _, action = approved(governed)
    posts = []

    def handler(request):
        if request.method == "POST":
            posts.append(request)
            assert request.url.path == "/repos/test-org/demo/issues"
            assert request.content
            return httpx.Response(201, json=issue(action))
        return httpx.Response(200, json=issue(action))

    writer = GithubIssueWriter(
        settings.db_file,
        "test-org/demo",
        "synthetic-write-token",
        fixture=True,
        base_url="http://127.0.0.1:9",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ConflictError):
        writer.dispatch(action["action_id"], "forged" * 10)
    assert posts == []
    store, actor, claim, token = permit(settings, action)
    result = writer.dispatch(action["action_id"], token)
    assert result["state"] == "succeeded" and result["result"]["issue_number"] == 17
    with pytest.raises(ConflictError):
        writer.dispatch(action["action_id"], token)
    assert len(posts) == 1
    assert store.get_guard(action["approval_id"])["state"] == "consumed"
    store.release(actor, action["task_id"], claim)


def test_response_loss_is_unknown_and_reconciliation_never_reposts(governed):
    settings, _, _, action = approved(governed, "unknown")
    posts = []

    def handler(request):
        if request.method == "POST":
            posts.append(1)
            raise httpx.ReadTimeout("response lost")
        return httpx.Response(200, json=[issue(action)])

    writer = GithubIssueWriter(
        settings.db_file,
        "test-org/demo",
        "synthetic-write-token",
        fixture=True,
        base_url="http://127.0.0.1:9",
        transport=httpx.MockTransport(handler),
    )
    _, _, _, token = permit(settings, action)
    assert writer.dispatch(action["action_id"], token)["state"] == "unknown"
    assert writer.reconcile(action["action_id"])["state"] == "succeeded"
    assert len(posts) == 1


@pytest.mark.parametrize(
    "mutation", ["revoke", "requester_role", "approver_role", "expired", "cancel"]
)
def test_revocation_expiry_and_cancel_before_consume_block_post(governed, mutation):
    settings, auth, principals, action = approved(governed, mutation)
    store, actor, claim, token = permit(settings, action)
    if mutation == "revoke":
        ApprovalService(settings).revoke(principals["alice"], action["approval_id"], 2)
    elif mutation == "requester_role":
        auth.set_roles("alice", "default", [])
    elif mutation == "approver_role":
        auth.set_roles("bob", "default", [])
    elif mutation == "expired":
        store.clock = lambda: action["expires_at"] + 1
    else:
        store.request_cancel(principals["alice"], action["action_id"])
    with pytest.raises(ConflictError):
        store.consume(action["action_id"], token, "test-org/demo")
    assert store.operation(action["operation_id"])["state"] == "prepared"


def test_concurrent_consumption_has_one_winner(governed):
    settings, _, _, action = approved(governed, "race")
    store, _, _, token = permit(settings, action)
    barrier = Barrier(2)

    def consume(_):
        barrier.wait(timeout=10)
        try:
            store.consume(action["action_id"], token, "test-org/demo")
            return "sent"
        except ConflictError:
            return "blocked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(consume, range(2))) == ["blocked", "sent"]
    assert store.operation(action["operation_id"])["state"] == "dispatching"


def test_cancel_and_dispatch_compete_in_one_transaction_order(governed):
    settings, _, principals, action = approved(governed, "cancel-race")
    store, _, _, token = permit(settings, action)
    barrier = Barrier(2)

    def dispatch():
        barrier.wait(timeout=10)
        try:
            store.consume(action["action_id"], token, "test-org/demo")
            return "dispatched"
        except ConflictError:
            return "blocked"

    def cancel():
        barrier.wait(timeout=10)
        return store.request_cancel(principals["alice"], action["action_id"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        dispatch_result = pool.submit(dispatch)
        cancel_result = pool.submit(cancel)
        outcome = (dispatch_result.result(), cancel_result.result())
    assert outcome in {("blocked", "cancelled"), ("dispatched", "action_in_flight")}
    assert store.operation(action["operation_id"])["state"] == (
        "prepared" if outcome[0] == "blocked" else "dispatching"
    )


@pytest.mark.parametrize("mutation", ["repository", "hash", "operation_hash", "attempt"])
def test_permit_cannot_outlive_snapshot_or_run_binding(governed, mutation):
    settings, _, _, action = approved(governed, "binding-" + mutation)
    store, _, _, token = permit(settings, action)
    repository = "test-org/demo"
    if mutation == "repository":
        repository = "test-org/other"
    else:
        with store.connect(immediate=True) as conn:
            if mutation == "hash":
                conn.execute("UPDATE dp_action_guards SET action_hash='tampered'")
            elif mutation == "operation_hash":
                conn.execute("UPDATE dp_operations SET action_hash='tampered'")
            else:
                conn.execute(
                    "UPDATE dp_task_runs SET attempt_no=attempt_no+1 WHERE task_id=?",
                    (action["task_id"],),
                )
    with pytest.raises(ConflictError):
        store.consume(action["action_id"], token, repository)
    assert store.operation(action["operation_id"])["state"] == "prepared"


def test_expired_claim_cannot_dispatch_after_new_worker_claims(governed):
    settings, _, _, action = approved(governed, "stale-worker")
    store, actor, claim, token = permit(settings, action)
    with store.connect(immediate=True) as conn:
        conn.execute("UPDATE dp_worker_claims SET lease_expires_at=0")
    replacement = ServiceActor("replacement")
    new_claim = store.claim(replacement, action["task_id"])
    assert new_claim and new_claim != claim
    with pytest.raises(ConflictError):
        store.consume(action["action_id"], token, "test-org/demo")
    store.release(actor, action["task_id"], claim)
    assert store.claim(ServiceActor("third-worker"), action["task_id"]) is None
    new_token = store.issue_permit(replacement, action["action_id"], new_claim, "test-org/demo")
    store.consume(action["action_id"], new_token, "test-org/demo")
    assert store.operation(action["operation_id"])["state"] == "dispatching"


def test_fixture_endpoint_requires_explicit_localhost_and_no_model_key_in_writer_env(governed):
    from devpilot.governance.writer_client import writer_environment

    settings, _, _, _ = approved(governed, "endpoint")
    with pytest.raises(ValueError):
        GithubIssueWriter(
            settings.db_file, "test-org/demo", "token", base_url="https://example.com"
        )
    with pytest.raises(ValueError):
        GithubIssueWriter(
            settings.db_file,
            "test-org/demo",
            "token",
            base_url="https://example.com",
            fixture=True,
        )
    env = writer_environment("synthetic-write-token")
    assert set(env) <= {
        "SYSTEMROOT",
        "WINDIR",
        "PATH",
        "PATHEXT",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "PYTHONUTF8",
        "GITHUB_WRITE_TOKEN",
    }
    assert "MODEL_API_KEY" not in env and "GITHUB_TOKEN" not in env


def test_native_run_resumes_once_and_recovery_is_idempotent(governed):
    from devpilot.governance.recovery import RecoveryService

    settings, _, principals, action = approved(governed, "native-resume")
    requests = []

    def handler(request):
        requests.append(request.method)
        return httpx.Response(
            201 if request.method == "POST" else 200,
            json=issue(action),
        )

    async def fake_writer(settings, repository, name, arguments):
        writer = GithubIssueWriter(
            settings.db_file,
            repository,
            "fixture-token",
            fixture=True,
            base_url="http://127.0.0.1:9",
            transport=httpx.MockTransport(handler),
        )
        if name == "dispatch_github_issue":
            result = writer.dispatch(arguments["action_id"], arguments["permit"])
        else:
            result = writer.reconcile(arguments["action_id"], arguments.get("issue_number"))
        return {"state": result["state"], "result": result["result"]}

    worker = RecoveryService(settings, writer=fake_writer)
    result = worker.resume(principals["alice"], action["task_id"])
    assert result["status"] == "COMPLETED" and result["task_completed"]
    assert result["issue_number"] == 17 and result["operation_state"] == "succeeded"
    assert result["run_id"] != result["task_id"]
    assert result["native_status"] == "COMPLETED"
    assert requests == ["POST", "GET"]
    worker.recover_pending(worker.actor)
    assert requests == ["POST", "GET"]
    again = worker.resume(principals["alice"], action["task_id"])
    assert again["issue_number"] == 17 and requests == ["POST", "GET"]


def test_in_flight_cancel_and_reconcile_preserve_actual_remote_success(governed):
    settings, _, principals, action = approved(governed, "late-cancel")
    store, _, _, token = permit(settings, action)
    store.consume(action["action_id"], token, "test-org/demo")
    from devpilot.governance.recovery import RecoveryService

    async def fake_writer(settings, repository, name, arguments):
        assert name == "reconcile_github_issue"
        writer = GithubIssueWriter(
            settings.db_file,
            repository,
            "fixture-token",
            fixture=True,
            base_url="http://127.0.0.1:9",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=[issue(action)])
            ),
        )
        result = writer.reconcile(arguments["action_id"])
        return {"state": result["state"], "result": result["result"]}

    service = RecoveryService(settings, writer=fake_writer)
    cancelled = service.cancel(principals["alice"], action["task_id"])
    assert cancelled["cancel_result"] == "action_in_flight"
    assert cancelled["task"]["status"] == "CANCEL_REQUESTED"
    recovered = service.reconcile(principals["alice"], action["task_id"])
    assert recovered["status"] == "COMPLETED" and recovered["task_completed"]
    assert recovered["late_cancel"] is True and recovered["issue_number"] == 17
    assert recovered["native_status"] == "PAUSED"


def test_unknown_without_unique_remote_match_never_reposts(governed):
    settings, _, _, action = approved(governed, "ambiguous")
    _, _, _, token = permit(settings, action)
    posts = []

    def handler(request):
        if request.method == "POST":
            posts.append(1)
            raise httpx.ReadTimeout("response lost")
        if request.url.path.endswith("/17"):
            return httpx.Response(200, json=issue(action, 17))
        return httpx.Response(200, json=[issue(action, 17), issue(action, 18)])

    writer = GithubIssueWriter(
        settings.db_file,
        "test-org/demo",
        "fixture-token",
        fixture=True,
        base_url="http://127.0.0.1:9",
        transport=httpx.MockTransport(handler),
    )
    assert writer.dispatch(action["action_id"], token)["state"] == "unknown"
    assert writer.reconcile(action["action_id"])["state"] == "unknown"
    assert posts == [1]
    assert writer.reconcile(action["action_id"], issue_number=17)["state"] == "succeeded"
    assert posts == [1]


def test_waiting_approval_cancel_is_durable_and_blocks_resume(governed):
    from devpilot.governance.recovery import RecoveryService

    settings, _, principals = governed
    service = RecoveryService(settings)
    action = service.propose(principals["alice"], "source-task", "cancel-waiting")
    cancelled = service.cancel(principals["alice"], action["task_id"])
    assert cancelled["cancel_result"] == "cancelled"
    assert cancelled["task"]["status"] == "CANCELLED"
    assert service.resume(principals["alice"], action["task_id"])["status"] == "CANCELLED"
    assert service.execution.operation(action["operation_id"])["state"] == "prepared"
    assert cancelled["task"]["native_status"] == "CANCELLED"


def test_revoked_approver_and_expired_approval_fail_on_recovery(governed):
    from devpilot.governance.recovery import RecoveryService

    settings, auth, principals, action = approved(governed, "revoked-after-approval")
    service = RecoveryService(settings, writer=lambda *args: None)
    auth.set_roles("bob", "default", [])
    result = service.resume(principals["alice"], action["task_id"])
    assert result["status"] == "ERROR" and result["outcome"] == "failed"
    assert service.execution.operation(action["operation_id"])["state"] == "prepared"
    assert service.execution.get_guard(action["approval_id"])["state"] == "revoked"

    auth.set_roles("bob", "default", ["approver"])
    later = approved(governed, "expired-after-approval")[3]
    expired = RecoveryService(
        settings, writer=lambda *args: None, clock=lambda: later["expires_at"] + 1
    )
    result = expired.resume(principals["alice"], later["task_id"])
    assert result["status"] == "ERROR" and result["outcome"] == "failed"
    assert expired.execution.get_guard(later["approval_id"])["state"] == "expired"


def test_real_stdio_writer_discovers_only_governed_tools_and_posts_once(governed):
    from pydantic import SecretStr

    from devpilot.governance.writer_client import writer_call

    settings, _, _, action = approved(governed, "real-stdio")
    posts = []

    class GithubFixture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, status, data):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            posts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.respond(201, issue(action))

        def do_GET(self):
            self.respond(200, issue(action))

    server = ThreadingHTTPServer(("127.0.0.1", 0), GithubFixture)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        cfg = settings.model_copy(update={"github_write_token": SecretStr("synthetic-write-token")})
        store, _, _, token = permit(settings, action)
        result = asyncio.run(
            writer_call(
                cfg,
                "test-org/demo",
                "dispatch_github_issue",
                {"action_id": action["action_id"], "permit": token},
                fixture_url=f"http://127.0.0.1:{server.server_port}",
            )
        )
        assert result["state"] == "succeeded"
        assert len(posts) == 1 and posts[0] == {
            "title": action["payload"]["title"],
            "body": action["payload"]["body"],
        }
        assert store.operation(action["operation_id"])["state"] == "succeeded"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
