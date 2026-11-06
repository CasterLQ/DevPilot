import pytest
from fastapi.testclient import TestClient
from test_approvals import governed as governed

from devpilot.main import create_app


def test_authenticated_action_approval_preview_and_task_query_are_consistent(governed):
    settings, auth, p = governed
    headers = {user: {"Authorization": "Bearer " + auth.issue_token(user)} for user in p}
    with TestClient(create_app(settings)) as client:
        assert (
            client.post("/devpilot/actions", json={"source_task_id": "source-task"}).status_code
            == 401
        )
        proposed = client.post(
            "/devpilot/actions",
            headers={**headers["alice"], "Idempotency-Key": "api-key"},
            json={"source_task_id": "source-task"},
        )
        assert proposed.status_code == 202, proposed.text
        action = proposed.json()
        assert proposed.headers["X-Task-ID"] == action["task_id"]
        assert client.get(proposed.headers["Location"], headers=headers["alice"]).status_code == 200
        assert action["native_status"] == "PAUSED" and not action["task_completed"]
        queried = client.get("/devpilot/tasks/" + action["task_id"], headers=headers["alice"])
        assert queried.status_code == 200 and queried.json()["status"] == "PAUSED"
        assert queried.json()["kind"] == "github_issue"
        assert queried.json()["native_status"] == "PAUSED"
        assert queried.json()["content"] is None
        preview = client.get("/devpilot/actions/" + action["action_id"], headers=headers["bob"])
        assert preview.status_code == 200 and preview.json()["payload"] == action["payload"]
        assert "credential_id" not in preview.text and "context_manifest" not in preview.text
        assert client.get("/devpilot/tasks/source-task", headers=headers["bob"]).status_code in {
            403,
            404,
        }
        assert (
            client.get(
                "/devpilot/actions/" + action["action_id"], headers=headers["outsider"]
            ).status_code
            == 404
        )
        assert (
            client.get(
                "/devpilot/approvals", params={"project_id": "default"}, headers=headers["bob"]
            ).json()["total"]
            == 1
        )
        decided = client.post(
            "/devpilot/approvals/" + action["approval_id"] + "/decision",
            headers=headers["bob"],
            json={"decision": "approve", "expected_version": 1},
        )
        assert decided.status_code == 200 and decided.json()["execution_state"] == "ready"
        assert (
            decided.json()["native_status"] == "PAUSED"
            and decided.json()["task_completed"] is False
        )
        query = client.get("/devpilot/tasks/" + action["task_id"], headers=headers["alice"]).json()
        assert query["status"] == "PENDING" and not query["task_completed"]
        assert (
            client.post(
                "/devpilot/approvals/" + action["approval_id"] + "/revoke",
                headers=headers["alice"],
                json={"expected_version": decided.json()["version"]},
            ).status_code
            == 200
        )
    with TestClient(create_app(settings)) as fresh:
        persisted = fresh.get("/devpilot/actions/" + action["action_id"], headers=headers["alice"])
        assert persisted.json()["execution_state"] == "revoked"
        query = fresh.get("/devpilot/tasks/" + action["task_id"], headers=headers["alice"]).json()
        assert query["outcome"] == persisted.json()["outcome"] == "failed"
        assert query["reason_code"] == "approval_revoked"
        assert query["native_status"] == "PAUSED" and not query["task_completed"]


@pytest.mark.parametrize(
    "body",
    [
        {"decision": "approve", "expected_version": True},
        {"decision": "approve", "expected_version": 1, "confirmed": True},
    ],
)
def test_http_approval_cannot_accept_forged_native_requirement(governed, body):
    settings, auth, p = governed
    from devpilot.governance.approvals import ActionService

    action = ActionService(settings).propose(p["alice"], "source-task", "forged")
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/devpilot/approvals/" + action["approval_id"] + "/decision",
            headers={"Authorization": "Bearer " + auth.issue_token("bob")},
            json=body,
        )
        assert response.status_code == 422
