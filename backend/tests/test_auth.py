import sqlite3
from dataclasses import FrozenInstanceError

import pytest
from fastapi.testclient import TestClient

from devpilot.auth.service import AuthService
from devpilot.config import Settings
from devpilot.main import create_app


def service(tmp_path, clock=lambda: 1000):
    from devpilot.auth.service import AuthService

    return AuthService(tmp_path / "auth.db", clock=clock)


def test_token_authentication_storage_and_principal(tmp_path):
    from devpilot.auth.contracts import AuthenticationError

    auth = service(tmp_path)
    auth.create_user("alice")
    token = auth.issue_token("alice")
    other = auth.issue_token("alice")
    assert token != other and len(token) >= 40
    principal = auth.authenticate(token)
    assert principal.user_id == "alice" and principal.credential_id
    with pytest.raises(FrozenInstanceError):
        principal.user_id = "bob"
    with sqlite3.connect(auth.path) as conn:
        dump = "\n".join(conn.iterdump())
    assert token not in dump and other not in dump
    with pytest.raises(AuthenticationError):
        auth.authenticate("forged")


def test_revocation_expiry_and_disabled_user_recheck_existing_principal(tmp_path):
    from devpilot.auth.contracts import AuthenticationError

    now = [1000]
    auth = service(tmp_path, lambda: now[0])
    auth.create_user("alice")
    token = auth.issue_token("alice", ttl_seconds=10)
    principal = auth.authenticate(token)
    auth.set_active("alice", False)
    with pytest.raises(AuthenticationError):
        auth.validate_principal(principal)
    auth.set_active("alice", True)
    auth.validate_principal(principal)
    now[0] = 1010
    with pytest.raises(AuthenticationError):
        auth.authenticate(token)
    now[0] = 1000
    auth.revoke_token(principal.credential_id)
    with pytest.raises(AuthenticationError):
        auth.validate_principal(principal)


def test_no_unknown_inactive_user_or_invalid_ttl_issuance(tmp_path):
    from devpilot.auth.contracts import AuthenticationError

    auth = service(tmp_path)
    with pytest.raises(AuthenticationError):
        auth.issue_token("unknown")
    auth.create_user("alice")
    with pytest.raises(ValueError):
        auth.issue_token("alice", ttl_seconds=0)
    auth.set_active("alice", False)
    auth.create_user("alice")
    with pytest.raises(AuthenticationError):
        auth.issue_token("alice")


def http_setup(tmp_path):
    cfg = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "http.db").as_posix(),
        vector_dir=tmp_path / "vectors",
        model_provider="mock",
    )
    auth = AuthService(cfg.db_file)
    auth.create_user("alice")
    auth.set_roles("alice", "default", ["developer"])
    token = auth.issue_token("alice")
    return cfg, auth, token


def test_http_business_requires_auth_and_rejects_forged_identity(tmp_path):
    cfg, auth, token = http_setup(tmp_path)
    with TestClient(create_app(cfg)) as client:
        assert client.get("/devpilot/memories").status_code == 401
        assert (
            client.get("/devpilot/memories", headers={"Authorization": "Bearer fake"}).status_code
            == 401
        )
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/devpilot/memories", headers=headers).status_code == 200
        assert client.get("/devpilot/memories?user_id=bob", headers=headers).status_code == 404
        assert (
            client.get("/devpilot/memories?user_id=alice&user_id=bob", headers=headers).status_code
            == 404
        )
        forged = client.post(
            "/devpilot/memories",
            headers=headers,
            json={"user_id": "bob", "message": "记住报告使用 JSON"},
        )
        assert forged.status_code == 403
        assert (
            client.post(
                "/devpilot/memories?user_id=bob",
                headers=headers,
                json={"message": "记住报告使用 JSON"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/devpilot/memories",
                headers={**headers, "Content-Type": "application/json"},
                content='{"user_id":"bob","user_id":"alice","message":"hello"}',
            ).status_code
            == 403
        )
        assert (
            client.get("/devpilot/memories?project_id=hidden", headers=headers).status_code == 404
        )
        auth.revoke_token(auth.authenticate(token).credential_id)
        assert client.get("/devpilot/memories", headers=headers).status_code == 401


def test_current_principal_endpoint_exposes_only_authorized_project_roles(tmp_path):
    cfg, auth, token = http_setup(tmp_path)
    headers = {"Authorization": "Bearer " + token}
    auth.create_user("bob")
    auth.set_roles("bob", "default", ["approver"])
    auth.set_roles("alice", "unknown", ["developer"])
    with TestClient(create_app(cfg)) as client:
        assert client.get("/devpilot/me").status_code == 401
        response = client.get("/devpilot/me", headers=headers)
        assert response.status_code == 200
        assert response.json() == {
            "user_id": "alice",
            "projects": [{"project_id": "default", "roles": ["developer"]}],
        }
        assert "credential_id" not in response.text


def test_native_form_same_subject_and_public_configuration_whitelist(tmp_path):
    cfg, auth, token = http_setup(tmp_path)
    with TestClient(create_app(cfg)) as client:
        assert (
            client.post("/workflows/devpilot-analysis/runs", data={"message": "hello"}).status_code
            == 401
        )
        headers = {"Authorization": "Bearer " + token}
        for data in ["user_id=bob&message=hello", "user_id=bob&user_id=alice&message=hello"]:
            assert (
                client.post(
                    "/workflows/devpilot-analysis/runs",
                    headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
                    content=data,
                ).status_code
                == 403
            )
        auth.set_roles("alice", "default", ["viewer"])
        assert (
            client.post(
                "/workflows/devpilot-analysis/runs", headers=headers, data={"message": "hello"}
            ).status_code
            == 403
        )
        assert (
            client.post("/devpilot/tasks", headers=headers, json={"message": "hello"}).status_code
            == 403
        )
        for path in [
            "/sessions",
            "/approvals",
            "/memories",
            "/workflows/devpilot-analysis/runs/x/continue",
        ]:
            assert client.post(path, headers=headers).status_code == 404
        assert client.get("/health").status_code == 200
        assert set(client.get("/config").json()) <= {"name", "authentication_required", "workflows"}
        assert str(cfg.db_file) not in client.get("/config").text


def test_local_cli_manage_user_token_roles_without_http_management(tmp_path, capsys):
    from devpilot.cli import main

    db = tmp_path / "cli.db"
    prefix = ["--db", str(db)]
    main(prefix + ["create-user", "cli-user"])
    main(prefix + ["set-roles", "cli-user", "default", "developer"])
    main(prefix + ["issue-token", "cli-user", "--ttl-seconds", "30"])
    token = capsys.readouterr().out.strip()
    assert len(token) >= 40
    auth = AuthService(db)
    principal = auth.authenticate(token)
    main(prefix + ["revoke-token", principal.credential_id])
    from devpilot.auth.contracts import AuthenticationError

    with pytest.raises(AuthenticationError):
        auth.authenticate(token)
    main(prefix + ["set-active", "cli-user", "false"])
    with pytest.raises(SystemExit) as exc:
        main(prefix + ["issue-token", "cli-user"])
    assert exc.value.code == 1
    assert token not in capsys.readouterr().err


def test_cli_empty_roles_revokes_project_access(tmp_path):
    from devpilot.auth.contracts import AuthorizationError
    from devpilot.auth.policy import Policy
    from devpilot.cli import main

    db = tmp_path / "roles-cli.db"
    prefix = ["--db", str(db)]
    main(prefix + ["create-user", "alice"])
    main(prefix + ["set-roles", "alice", "default", "developer"])
    auth = AuthService(db)
    principal = auth.authenticate(auth.issue_token("alice"))
    main(prefix + ["set-roles", "alice", "default"])
    with pytest.raises(AuthorizationError):
        Policy(auth).authorize(principal, "default", "tasks.run")


def test_cli_issuance_displays_revocation_id_separately(tmp_path, capsys):
    from devpilot.cli import main

    db = tmp_path / "id-cli.db"
    auth = AuthService(db)
    auth.create_user("alice")
    main(["--db", str(db), "issue-token", "alice"])
    captured = capsys.readouterr()
    principal = auth.authenticate(captured.out.strip())
    has_revocation_id = principal.credential_id in captured.err
    assert has_revocation_id is True
    assert captured.out.strip() not in captured.err


def test_native_implicit_identity_is_authenticated_and_token_is_not_persisted(tmp_path):
    cfg, auth, token = http_setup(tmp_path)
    with TestClient(create_app(cfg)) as client:
        headers = {"Authorization": "Bearer " + token}
        result = client.post(
            "/workflows/devpilot-analysis/runs",
            headers=headers,
            data={"message": "记住报告使用 Markdown", "stream": "false"},
        )
        assert result.status_code == 200
        task = client.get("/devpilot/tasks/" + result.json()["run_id"], headers=headers)
        assert task.status_code == 200
        assert task.json()["events"] and all(
            event["user_id"] == "alice" for event in task.json()["events"]
        )
        assert token not in result.text and token not in task.text
        with sqlite3.connect(cfg.db_file) as conn:
            assert token not in "\n".join(conn.iterdump())
        auth.set_active("alice", False)
        assert client.get("/devpilot/memories", headers=headers).status_code == 401


def test_auth_owned_connections_close_and_shared_connections_remain_open(tmp_path):
    auth = service(tmp_path)
    with auth.connect() as owned:
        assert owned.execute("SELECT 1").fetchone()[0] == 1
    closed = False
    try:
        owned.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        closed = True
    assert closed is True
    with sqlite3.connect(auth.path) as external:
        with auth.connect(external) as shared:
            assert shared is external
        assert external.execute("SELECT 1").fetchone()[0] == 1


@pytest.mark.parametrize(
    "media_type",
    ["application/vnd.api+json", "Application/JSON", "application/problem+json; charset=utf-8"],
)
def test_all_framework_json_media_types_reject_conflicting_duplicate_identity(tmp_path, media_type):
    cfg, auth, token = http_setup(tmp_path)
    with TestClient(create_app(cfg)) as client:
        response = client.post(
            "/devpilot/memories",
            headers={"Authorization": "Bearer " + token, "Content-Type": media_type},
            content='{"user_id":"bob","user_id":"alice","message":"remember output in Markdown"}',
        )
        assert response.status_code == 403
