import pytest
from fastapi.testclient import TestClient
from test_approvals import governed as governed
from test_approvals import seed_source

from devpilot.governance.approvals import ActionService, ApprovalService
from devpilot.main import create_app


def headers(auth, user):
    return {"Authorization": "Bearer " + auth.issue_token(user)}


def make_actions(governed):
    settings, auth, principals = governed
    auth.create_user("carol")
    auth.set_roles("carol", "default", ["developer"])
    carol = auth.authenticate(auth.issue_token("carol"))
    seed_source(settings, user="carol", task_id="carol-source")
    service = ActionService(settings)
    actions = [service.propose(principals["alice"], "source-task", key) for key in ("one", "two")]
    actions.append(service.propose(carol, "carol-source", "three"))
    with service.store.connect() as conn:
        conn.execute("UPDATE dp_actions SET created_at=123")
    return service, actions


def test_approval_list_filters_owner_state_and_stably_pages_before_projection(
    governed, monkeypatch
):
    settings, auth, principals = governed
    service, actions = make_actions(governed)
    calls = []
    original = ActionService.view

    def tracked(self, principal, action_id):
        calls.append(action_id)
        return original(self, principal, action_id)

    monkeypatch.setattr(ActionService, "view", tracked)
    with TestClient(create_app(settings)) as client:
        params = {"project_id": "default", "limit": 1}
        alice_headers = headers(auth, "alice")
        page = client.get("/devpilot/approvals", params=params, headers=alice_headers)
        assert page.status_code == 200
        data = page.json()
        own = sorted([a["action_id"] for a in actions[:2]], reverse=True)
        assert data["total"] == 2 and data["limit"] == 1 and data["offset"] == 0
        assert [a["action_id"] for a in data["approvals"]] == own[:1]
        assert calls == own[:1]
        later = client.get(
            "/devpilot/approvals", params={**params, "offset": 1}, headers=alice_headers
        ).json()
        assert [a["action_id"] for a in later["approvals"]] == own[1:]
        assert client.get(
            "/devpilot/approvals", params={**params, "offset": 99}, headers=alice_headers
        ).json() == {
            "approvals": [],
            "total": 2,
            "limit": 1,
            "offset": 99,
        }
        approver_headers = headers(auth, "bob")
        visible = client.get(
            "/devpilot/approvals", params={**params, "limit": 100}, headers=approver_headers
        ).json()
        assert visible["total"] == 3
        assert [a["action_id"] for a in visible["approvals"]] == sorted(
            [a["action_id"] for a in actions], reverse=True
        )
        assert all(
            "source_task_id" not in item and "run_id" not in item and "events" not in item
            for item in visible["approvals"]
        )
        ApprovalService(settings).decide(principals["bob"], actions[0]["approval_id"], "approve", 1)
        ready = client.get(
            "/devpilot/approvals",
            params={**params, "execution_state": "ready"},
            headers=alice_headers,
        ).json()
        assert ready["total"] == 1 and ready["approvals"][0]["action_id"] == actions[0]["action_id"]
        pending = client.get(
            "/devpilot/approvals",
            params={**params, "execution_state": "pending"},
            headers=alice_headers,
        ).json()
        assert (
            pending["total"] == 1
            and pending["approvals"][0]["action_id"] == actions[1]["action_id"]
        )


@pytest.mark.parametrize(
    "params",
    [
        {"execution_state": "approved"},
        {"limit": 0},
        {"offset": -1},
        {"project_id": "p" * 129},
    ],
)
def test_invalid_approval_query_parameters_are_rejected(governed, params):
    settings, auth, _ = governed
    with TestClient(create_app(settings)) as client:
        assert (
            client.get(
                "/devpilot/approvals",
                headers=headers(auth, "bob"),
                params={"project_id": "default", **params},
            ).status_code
            == 422
        )


def test_approver_downgrade_during_page_cannot_expose_old_total(governed, monkeypatch):
    settings, auth, principals = governed
    auth.set_roles("bob", "default", ["developer", "approver"])
    seed_source(settings, user="bob", task_id="bob-source")
    service = ActionService(settings)
    service.propose(principals["alice"], "source-task", "alice-action")
    own = service.propose(principals["bob"], "bob-source", "bob-action")
    with service.store.connect() as conn:
        conn.execute(
            "UPDATE dp_actions SET created_at=9999999999 WHERE action_id=?", (own["action_id"],)
        )
    original = ActionService.view

    def downgrade(self, principal, action_id):
        result = original(self, principal, action_id)
        if action_id == own["action_id"]:
            auth.set_roles("bob", "default", ["developer"])
        return result

    monkeypatch.setattr(ActionService, "view", downgrade)
    with TestClient(create_app(settings)) as client:
        response = client.get(
            "/devpilot/approvals?project_id=default&limit=1", headers=headers(auth, "bob")
        )
        assert response.status_code == 409


def test_account_revocation_during_page_is_rechecked(governed, monkeypatch):
    settings, auth, principals = governed
    ActionService(settings).propose(principals["alice"], "source-task", "one")
    original = ActionService.view

    def revoke(self, principal, action_id):
        result = original(self, principal, action_id)
        auth.set_active("bob", False)
        return result

    monkeypatch.setattr(ActionService, "view", revoke)
    with TestClient(create_app(settings)) as client:
        response = client.get(
            "/devpilot/approvals?project_id=default", headers=headers(auth, "bob")
        )
        assert response.status_code == 401


def test_approval_state_change_during_projection_requires_reload(governed, monkeypatch):
    settings, auth, principals = governed
    action = ActionService(settings).propose(principals["alice"], "source-task", "one")
    original = ActionService.view

    def decide(self, principal, action_id):
        if type(self) is ActionService:
            ApprovalService(settings).decide(principals["bob"], action["approval_id"], "approve", 1)
        return original(self, principal, action_id)

    monkeypatch.setattr(ActionService, "view", decide)
    with TestClient(create_app(settings)) as client:
        response = client.get(
            "/devpilot/approvals?project_id=default&execution_state=pending",
            headers=headers(auth, "alice"),
        )
        assert response.status_code == 409
