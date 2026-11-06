"""P2.5 persistent event replay, result contracts and governance privacy."""

import json
import socket
import subprocess
import sys
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from test_approvals import governed as governed

from devpilot.auth.policy import Policy
from devpilot.events import event_response
from devpilot.github_writer import GithubIssueWriter
from devpilot.governance.approvals import ApprovalService
from devpilot.governance.execution import ExecutionStore, ServiceActor
from devpilot.governance.recovery import RecoveryService
from devpilot.main import create_app
from devpilot.observability import TaskTraceEvent

RESULT_FIELDS = (
    "status",
    "lifecycle",
    "native_status",
    "outcome",
    "task_completed",
    "is_terminal",
    "reason_code",
    "operation_state",
    "issue_number",
    "issue_url",
    "late_cancel",
)


def frames(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    result = []
    for block in response.text.split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        event = json.loads(lines["data"])
        assert lines["id"] == event["event_id"]
        assert lines["event"] == event["event_type"]
        result.append(event)
    return result


def headers(auth, user="alice"):
    return {"Authorization": "Bearer " + auth.issue_token(user)}


def propose(governed, key="p25"):
    settings, auth, principals = governed
    service = ApprovalService(settings)
    action = service.propose(principals["alice"], "source-task", key)
    return settings, auth, principals, service, action


def assert_contract(*views):
    expected = {key: views[0][key] for key in RESULT_FIELDS}
    for view in views[1:]:
        assert {key: view[key] for key in RESULT_FIELDS} == expected


def test_waiting_approval_json_get_sse_and_preview_agree(governed):
    settings, auth, _, _, action = propose(governed)
    with TestClient(create_app(settings)) as client:
        task_url = "/devpilot/tasks/" + action["task_id"]
        owner = headers(auth)
        task = client.get(task_url, headers=owner).json()
        preview = client.get("/devpilot/actions/" + action["action_id"], headers=owner).json()
        replay = frames(client.get(task_url + "/events", headers=owner))
        assert_contract(action, task, preview, replay[-1]["result"])
        assert task["lifecycle"] == "waiting_approval"
        assert task["outcome"] is None and not task["task_completed"] and not task["is_terminal"]
        assert not any(event["event_type"] == "task_completed" for event in replay)
        assert [event["event_id"] for event in replay] == [e["event_id"] for e in task["events"]]
        assert (
            frames(
                client.get(task_url + "/events", headers={**owner, "Last-Event-ID": task["cursor"]})
            )
            == []
        )


@pytest.mark.parametrize("cursor", ["made-up", "999999999", "", "x" * 129])
def test_forged_event_cursor_is_rejected_before_stream(governed, cursor):
    settings, auth, _, _, action = propose(governed)
    with TestClient(create_app(settings)) as client:
        response = client.get(
            "/devpilot/tasks/" + action["task_id"] + "/events",
            headers={**headers(auth), "Last-Event-ID": cursor},
        )
        assert response.status_code == 400


def test_cross_task_and_duplicate_cursors_are_rejected(governed):
    settings, auth, principals, service, action = propose(governed)
    other = service.propose(principals["alice"], "source-task", "other")
    with TestClient(create_app(settings)) as client:
        owner = headers(auth)
        foreign = client.get("/devpilot/tasks/" + other["task_id"], headers=owner).json()["cursor"]
        url = "/devpilot/tasks/" + action["task_id"] + "/events"
        assert client.get(url, headers={**owner, "Last-Event-ID": foreign}).status_code == 400
        assert (
            client.get(
                url,
                headers=[*owner.items(), ("Last-Event-ID", foreign), ("Last-Event-ID", foreign)],
            ).status_code
            == 400
        )


def test_reconnect_replays_after_pause_and_survives_new_app(governed):
    settings, auth, principals, service, action = propose(governed)
    owner = headers(auth)
    url = "/devpilot/tasks/" + action["task_id"]
    with TestClient(create_app(settings)) as first:
        cursor = frames(first.get(url + "/events", headers=owner))[-1]["event_id"]
    service.decide(principals["bob"], action["approval_id"], "reject", 1)
    with TestClient(create_app(settings)) as fresh:
        replay = frames(fresh.get(url + "/events", headers=owner))
        assert replay[-1]["result"]["lifecycle"] == "failed"
        assert any(event["event_type"] == "task_paused" for event in replay)
        resumed = frames(fresh.get(url + "/events", headers={**owner, "Last-Event-ID": cursor}))
        assert all(event["event_id"] != cursor for event in resumed)
        task = fresh.get(url, headers=owner).json()
        assert_contract(task, resumed[-1]["result"])
        assert task["reason_code"] == "approval_rejected"
        assert not task["task_completed"] and task["is_terminal"]


def test_private_task_events_are_not_part_of_approver_preview(governed):
    settings, auth, principals, service, action = propose(governed)
    scope = service.scope(service.store.get_action(action["action_id"]))
    service.sink.emit(
        scope, "Context", "private_context", summary={"context_manifest": "private-sentinel"}
    )
    with TestClient(create_app(settings)) as client:
        url = "/devpilot/tasks/" + action["task_id"]
        for user in ("bob", "viewer", "outsider"):
            for suffix in ("", "/events"):
                assert client.get(url + suffix, headers=headers(auth, user)).status_code in {
                    403,
                    404,
                }
        assert client.get(url + "/events").status_code == 401
        preview = client.get(
            "/devpilot/approvals/" + action["approval_id"], headers=headers(auth, "bob")
        )
        assert preview.status_code == 200
        assert all(
            value not in preview.text
            for value in (
                "private-sentinel",
                "context_manifest",
                "events",
                "credential_id",
                "source_run_id",
            )
        )
        assert preview.json()["payload"] == action["payload"]
        assert (
            client.get(
                url + "/events", params={"project_id": "other"}, headers=headers(auth)
            ).status_code
            == 404
        )


def test_reconnect_header_on_post_does_not_start_another_analysis(governed):
    settings, auth, _, service, _ = propose(governed)
    with service.store.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM dp_tasks").fetchone()[0]
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/devpilot/tasks",
            headers={**headers(auth), "Last-Event-ID": "old"},
            json={"message": "分析仓库", "stream": True},
        )
        assert response.status_code == 400
    with service.store.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM dp_tasks").fetchone()[0] == before


def test_cancel_json_get_sse_preview_and_audit_agree(governed):
    settings, auth, _, _, action = propose(governed)
    with TestClient(create_app(settings)) as client:
        owner = headers(auth)
        url = "/devpilot/tasks/" + action["task_id"]
        cancelled = client.post(url + "/cancel", headers=owner).json()
        assert cancelled["cancel_result"] == "cancelled"
        task = client.get(url, headers=owner).json()
        preview = client.get("/devpilot/actions/" + action["action_id"], headers=owner).json()
        replay = frames(client.get(url + "/events", headers=owner))
        assert_contract(cancelled["task"], task, preview, replay[-1]["result"])
        assert task["lifecycle"] == "cancelled" and task["is_terminal"]
        assert not task["task_completed"]
        event = next(e for e in task["events"] if e["event_type"] == "cancellation_requested")
        assert event["summary"]["actor_type"] == "user" and event["summary"]["actor_id"] == "alice"


def test_rejected_recovery_attempt_has_scoped_permission_audit(governed):
    settings, auth, _, _, action = propose(governed)
    with TestClient(create_app(settings)) as client:
        url = "/devpilot/tasks/" + action["task_id"]
        assert client.post(url + "/resume", headers=headers(auth, "outsider")).status_code == 404
        task = client.get(url, headers=headers(auth)).json()
        event = next(e for e in task["events"] if e["event_type"] == "permission_denied")
        assert (
            event["summary"]["actor_type"] == "user" and event["summary"]["actor_id"] == "outsider"
        )
        assert event["summary"]["permission"] == "tasks.resume"
        assert not task["task_completed"]


def test_unknown_then_reconciled_success_has_consistent_result_and_clears_reason(
    governed, monkeypatch
):
    settings, auth, principals, approvals, action = propose(governed)
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    store = ExecutionStore(settings.db_file)
    actor = ServiceActor("first-worker")
    claim = store.claim(actor, action["task_id"])
    permit = store.issue_permit(actor, action["action_id"], claim, "test-org/demo")
    store.consume(action["action_id"], permit, "test-org/demo")
    store.release(actor, action["task_id"], claim)
    state = ["unknown"]

    async def writer(cfg, repository, name, arguments):
        assert name == "reconcile_github_issue"
        operation = store.record_result(
            action["operation_id"],
            state[0],
            number=88 if state[0] == "succeeded" else None,
            url="https://github.com/test-org/demo/issues/88" if state[0] == "succeeded" else None,
        )
        return {"state": operation["state"]}

    service = RecoveryService(settings, writer=writer)
    monkeypatch.setattr("devpilot.governance.api.RecoveryService", lambda cfg: service)
    with TestClient(create_app(settings)) as client:
        url = "/devpilot/tasks/" + action["task_id"]
        owner = headers(auth)
        unknown = client.post(url + "/reconcile", headers=owner, json={}).json()
        query = client.get(url, headers=owner).json()
        replay = frames(client.get(url + "/events", headers=owner))
        assert_contract(unknown, query, replay[-1]["result"])
        assert query["lifecycle"] == "reconciliation_required" and not query["is_terminal"]
        assert not query["task_completed"] and query["reason_code"] == "remote_result_unknown"
        state[0] = "succeeded"
        completed = client.post(url + "/reconcile", headers=owner, json={}).json()
        query = client.get(url, headers=owner).json()
        preview = client.get(
            "/devpilot/actions/" + action["action_id"], headers=headers(auth, "bob")
        ).json()
        replay = frames(
            client.get(url + "/events", headers={**owner, "Last-Event-ID": unknown["cursor"]})
        )
        assert_contract(completed, query, preview, replay[-1]["result"])
        assert query["reason_code"] is None and query["task_completed"]
        assert query["native_status"] == "PAUSED"  # observed native state is retained
        assert query["content"]["issue_number"] == query["issue_number"] == 88


class ConnectedRequest:
    async def is_disconnected(self):
        return False


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["roles", "token", "active"])
async def test_open_stream_stops_sending_data_after_access_is_revoked(governed, change):
    settings, auth, principals, service, action = propose(governed)
    scope = service.scope(service.store.get_action(action["action_id"]))
    policy = Policy(auth)
    principal = principals["alice"]
    response = event_response(
        ConnectedRequest(),
        service.sink,
        scope,
        lambda: policy.authorize(principal, "default", "tasks.read", "alice"),
    )
    iterator = response.body_iterator
    assert "event: task_started" in await anext(iterator)
    if change == "roles":
        auth.set_roles("alice", "default", [])
    elif change == "token":
        auth.revoke_token(principal.credential_id)
    else:
        auth.set_active("alice", False)
    with pytest.raises(StopAsyncIteration):
        await anext(iterator)


def test_publish_audit_tracks_human_and_service_without_credentials(governed, monkeypatch):
    settings, auth, principals, approvals, action = propose(governed)
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    posts = []

    def handler(request):
        if request.method == "POST":
            posts.append(request)
        return httpx.Response(
            201 if request.method == "POST" else 200,
            json={
                "number": 92,
                "html_url": "https://github.com/test-org/demo/issues/92",
                "title": action["payload"]["title"],
                "body": action["payload"]["body"],
            },
        )

    async def writer(cfg, repository, name, arguments):
        assert name == "dispatch_github_issue"
        result = GithubIssueWriter(
            cfg.db_file,
            repository,
            "fixture-write-secret",
            fixture=True,
            base_url="http://127.0.0.1:9",
            transport=httpx.MockTransport(handler),
        ).dispatch(arguments["action_id"], arguments["permit"])
        return {"state": result["state"]}

    service = RecoveryService(settings, actor=ServiceActor("p25-worker"), writer=writer)
    monkeypatch.setattr("devpilot.governance.api.RecoveryService", lambda cfg: service)
    with TestClient(create_app(settings)) as client:
        owner = headers(auth)
        url = "/devpilot/tasks/" + action["task_id"]
        resumed = client.post(url + "/resume", headers=owner)
        assert resumed.status_code == 200
        query = client.get(url, headers=owner).json()
        replay = frames(client.get(url + "/events", headers=owner))
        assert_contract(resumed.json(), query, replay[-1]["result"])
        assert resumed.json()["events"] == query["events"]
        assert len(posts) == 1 and query["task_completed"]
        events = {event["event_type"]: event for event in query["events"]}
        for event_type, actor_type, actor_id in (
            ("action_proposed", "user", "alice"),
            ("approval_approved", "user", "bob"),
            ("resume_requested", "user", "alice"),
            ("worker_claim_acquired", "service", "p25-worker"),
            ("recovery_started", "service", "p25-worker"),
            ("authorization_checked", "service", "p25-worker"),
            ("operation_dispatching", "service", "p25-worker"),
            ("operation_succeeded", "service", "governed-writer"),
            ("worker_claim_released", "service", "p25-worker"),
        ):
            event = events[event_type]
            assert event["summary"]["actor_type"] == actor_type
            assert event["summary"]["actor_id"] == actor_id
            assert event["summary"]["action_id"] == action["action_id"]
            assert event["run_id"] == query["run_id"] and event["attempt_no"] == query["attempt_no"]
        assert "fixture-write-secret" not in json.dumps(query)
        assert "Bearer " not in json.dumps(query) and "credential_id" not in json.dumps(query)


def test_dispatch_audit_failure_rolls_back_send_authority(governed, monkeypatch):
    settings, _, principals, approvals, action = propose(governed)
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    store = ExecutionStore(settings.db_file)
    actor = ServiceActor("audit-worker")
    claim = store.claim(actor, action["task_id"])
    permit = store.issue_permit(actor, action["action_id"], claim, "test-org/demo")
    original = TaskTraceEvent.model_dump

    def fail_dispatch(self, *args, **kwargs):
        if self.event_type == "operation_dispatching":
            raise RuntimeError("audit persistence interrupted")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(TaskTraceEvent, "model_dump", fail_dispatch)
    with pytest.raises(RuntimeError):
        store.consume(action["action_id"], permit, "test-org/demo")
    assert store.operation(action["operation_id"])["state"] == "prepared"
    assert store.get_guard(action["approval_id"])["state"] == "ready"


def test_new_process_event_is_replayed_with_persistent_sequence(governed):
    settings, auth, _, service, action = propose(governed)
    scope = service.scope(service.store.get_action(action["action_id"]))
    before = service.sink.result(scope)
    code = (
        "import json,sys; from pathlib import Path; "
        "from devpilot.contracts import TaskScope; from devpilot.observability import TraceSink; "
        "s=TaskScope(**json.loads(sys.argv[2])); "
        "TraceSink(Path(sys.argv[1])).emit(s,'Service','cross_process_progress',status='running')"
    )
    child = subprocess.run(
        [sys.executable, "-c", code, str(settings.db_file), scope.model_dump_json()],
        capture_output=True,
        timeout=30,
    )
    assert child.returncode == 0, child.stderr.decode(errors="replace")[-1000:]
    with TestClient(create_app(settings)) as fresh:
        replay = frames(
            fresh.get(
                "/devpilot/tasks/" + action["task_id"] + "/events",
                headers={**headers(auth), "Last-Event-ID": before["cursor"]},
            )
        )
        assert len(replay) == 1 and replay[0]["event_type"] == "cross_process_progress"
        assert replay[0]["sequence"] > before["last_sequence"]


@pytest.mark.parametrize("mode", ["reconnect", "revoke"])
def test_real_http_get_stream_disconnect_reconnect_and_live_revocation(governed, mode):
    settings, auth, principals, approvals, action = propose(governed)
    scope = approvals.scope(approvals.store.get_action(action["action_id"]))
    paused = approvals.sink.result(scope)
    approvals.decide(principals["bob"], action["approval_id"], "approve", 1)
    owner = headers(auth)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), log_level="critical", lifespan="off")
    )
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.01)
        assert server.started
        url = "/devpilot/tasks/" + action["task_id"]
        with httpx.Client(base_url=address, timeout=15) as client:
            with client.stream(
                "GET", url + "/events", headers={**owner, "Last-Event-ID": paused["cursor"]}
            ) as stream:
                assert stream.status_code == 200
                lines = stream.iter_lines()
                approved = next(json.loads(line[6:]) for line in lines if line.startswith("data: "))
                assert approved["event_type"] == "approval_approved"
                if mode == "revoke":
                    auth.revoke_token(
                        auth.authenticate(owner["Authorization"].split()[1]).credential_id
                    )
                    approvals.sink.emit(scope, "Service", "must_not_be_delivered", status="running")
                    assert not [line for line in lines if line.startswith("data: ")]
                    assert client.get(url + "/events", headers=owner).status_code == 401
                else:
                    stream.close()
            if mode == "reconnect":
                code = (
                    "import json,sys; from pathlib import Path; "
                    "from devpilot.contracts import TaskScope; from devpilot.observability import TraceSink; "
                    "s=TaskScope(**json.loads(sys.argv[2])); "
                    "TraceSink(Path(sys.argv[1])).emit(s,'Service','cross_process_progress',status='running')"
                )
                child = subprocess.run(
                    [sys.executable, "-c", code, str(settings.db_file), scope.model_dump_json()],
                    capture_output=True,
                    timeout=30,
                )
                assert child.returncode == 0
                approvals.revoke(principals["alice"], action["approval_id"], 2)
                replay = frames(
                    client.get(
                        url + "/events", headers={**owner, "Last-Event-ID": approved["event_id"]}
                    )
                )
                assert [e["event_type"] for e in replay] == [
                    "cross_process_progress",
                    "task_failed",
                ]
                query = client.get(url, headers=owner).json()
                assert_contract(query, replay[-1]["result"])
                assert query["run_id"] == paused["run_id"]
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        sock.close()
    assert not thread.is_alive()
