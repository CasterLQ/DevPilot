from fastapi.testclient import TestClient
from test_approvals import governed as governed

from devpilot.governance.approvals import ActionService
from devpilot.main import create_app


def test_resume_cancel_reconcile_require_scoped_roles(governed):
    settings, auth, principals = governed
    action = ActionService(settings).propose(principals["alice"], "source-task", "http-control")
    headers = {user: {"Authorization": "Bearer " + auth.issue_token(user)} for user in principals}
    with TestClient(create_app(settings)) as client:
        task = action["task_id"]
        for suffix, body in (("resume", None), ("cancel", None), ("reconcile", {})):
            path = f"/devpilot/tasks/{task}/{suffix}"
            assert client.post(path, json=body).status_code == 401
            assert client.post(path, headers=headers["viewer"], json=body).status_code in {403, 404}
            assert client.post(path, headers=headers["outsider"], json=body).status_code == 404
        assert (
            client.post(f"/devpilot/tasks/{task}/resume", headers=headers["bob"]).status_code == 404
        )
        assert (
            client.post(f"/devpilot/tasks/{task}/cancel", headers=headers["bob"]).status_code == 404
        )
        # A missing write token fails before the native paused run is continued.
        assert (
            client.post(f"/devpilot/tasks/{task}/resume", headers=headers["alice"]).status_code
            == 409
        )
        assert (
            client.post(
                f"/devpilot/tasks/{task}/reconcile", headers=headers["bob"], json={}
            ).status_code
            == 409
        )
        cancelled = client.post(f"/devpilot/tasks/{task}/cancel", headers=headers["alice"])
        assert cancelled.status_code == 200 and cancelled.json()["task"]["status"] == "CANCELLED"
        query = client.get(f"/devpilot/tasks/{task}", headers=headers["alice"])
        assert query.status_code == 200 and query.json()["outcome"] == "cancelled"
        assert query.json()["task_completed"] is False
