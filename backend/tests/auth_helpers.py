"""Explicit synthetic identities for legacy business tests; security tests use TestClient."""

from fastapi.testclient import TestClient


def synthetic_headers(auth, user_id, project_id="default"):
    auth.create_user(user_id)
    auth.set_roles(user_id, project_id, ["developer"])
    return {"Authorization": "Bearer " + auth.issue_token(user_id)}


class AuthenticatedClient(TestClient):
    __test__ = False

    def request(self, method, url, **kwargs):
        params = kwargs.get("params") or {}
        body = kwargs.get("json") or kwargs.get("data") or {}
        user_id = (
            (body.get("user_id") if isinstance(body, dict) else None)
            or (params.get("user_id") if isinstance(params, dict) else None)
            or "test-user"
        )
        headers = dict(kwargs.get("headers") or {})
        if not any(key.lower() == "authorization" for key in headers):
            project_id = (
                (body.get("project_id") if isinstance(body, dict) else None)
                or (params.get("project_id") if isinstance(params, dict) else None)
                or "default"
            )
            headers.update(synthetic_headers(self.app.state.auth_service, user_id, project_id))
        kwargs["headers"] = headers
        return super().request(method, url, **kwargs)
