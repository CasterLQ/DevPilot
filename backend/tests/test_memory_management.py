import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from agno.memory import UserMemory
from fastapi.testclient import TestClient

from devpilot.config import Settings
from devpilot.contracts import MemoryCandidate, TaskScope
from devpilot.main import create_app
from devpilot.memory.service import MemoryService


@pytest.fixture
def memories(tmp_path):
    projects = tmp_path / "projects.json"
    projects.write_text(
        json.dumps(
            [
                {
                    "project_id": "other",
                    "workspace_root": "other/workspace",
                    "knowledge_dir": "other/knowledge",
                    "vector_dir": "other/vectors",
                }
            ]
        ),
        encoding="utf-8",
    )
    cfg = Settings(
        _env_file=None,
        model_provider="mock",
        model_api_key="",
        github_token="",
        github_write_token="",
        database_url="sqlite:///" + (tmp_path / "memory.db").as_posix(),
        workspace_root=tmp_path / "workspace",
        knowledge_dir=tmp_path / "knowledge",
        vector_dir=tmp_path / "vectors",
        projects_file=projects,
    )
    app = create_app(cfg)
    auth = app.state.auth_service
    headers = {}
    for user, role in (
        ("alice", "developer"),
        ("bob", "developer"),
        ("reader", "viewer"),
        ("approver", "approver"),
    ):
        auth.create_user(user)
        for project in ("default", "other"):
            auth.set_roles(user, project, [role])
        headers[user] = {"Authorization": "Bearer " + auth.issue_token(user)}
    service = MemoryService(cfg)

    def scope(user="alice", project="default"):
        return TaskScope(
            user_id=user, project_id=project, session_id="memory-test", task_id="memory-test"
        )

    def seed(key, value, *, user="alice", project="default", kind="user_preference", updated=100):
        current = scope(user, project)
        level = "user" if kind == "user_preference" else "project"
        item = service.store.upsert(
            current,
            MemoryCandidate(
                key=key,
                value=value,
                kind=kind,
                scope=level,
                source_type="task_execution" if kind == "task_episode" else "user_explicit",
                source_ref="synthetic-source",
                source_quote=value,
            ),
        ).model_copy(update={"updated_at": updated})
        service.store.manager.add_user_memory(
            UserMemory(memory=item.model_dump_json(), memory_id=item.id),
            user_id=service.store.owner(current, level),
        )
        return item

    with TestClient(app) as client:
        yield SimpleNamespace(
            cfg=cfg,
            auth=auth,
            headers=headers,
            service=service,
            scope=scope,
            seed=seed,
            client=client,
        )


def get(env, user="alice", **params):
    return env.client.get(
        "/devpilot/memories", headers=env.headers[user], params={"project_id": "default", **params}
    )


def test_search_pagination_scope_and_stable_ties(memories):
    e = memories
    a = e.seed("language", "JSON 100%_")
    b = e.seed("format", "json report")
    e.seed("framework", "FastAPI", kind="project_fact")
    e.seed("private", "JSON 100%_", user="bob")
    e.seed("foreign", "JSON 100%_", kind="project_fact", project="other")
    e.seed("episode", "JSON 100%_", kind="task_episode")
    page = get(e, q="JSON", scope="user", kind="user_preference", limit=1).json()
    ordered = sorted([a.id, b.id], reverse=True)
    assert page["total"] == 2 and page["limit"] == 1 and page["offset"] == 0
    assert [item["id"] for item in page["memories"]] == ordered[:1]
    assert [
        item["id"] for item in get(e, q="json", limit=1, offset=1).json()["memories"]
    ] == ordered[1:]
    assert get(e, q="%_").json()["total"] == 1
    assert get(e, q="' OR 1=1 --").json()["total"] == 0
    assert get(e, q="LANGUAGE").json()["total"] == 1
    assert get(e, kind="project_fact", scope="user").json()["total"] == 0
    empty = get(e, q="json", limit=1, offset=50).json()
    assert empty == {"memories": [], "total": 2, "limit": 1, "offset": 50}
    legacy = get(e).json()
    assert len(legacy["memories"]) == legacy["total"] == 3 and legacy["limit"] is None
    other = get(e, project_id="other").json()
    assert {item["id"] for item in other["memories"] if item["scope"] == "user"} == {a.id, b.id}


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"q": "x" * 201}, {"kind": "task_episode"}],
)
def test_invalid_memory_query_parameters_are_rejected(memories, params):
    assert get(memories, **params).status_code == 422


def test_expired_records_do_not_contribute_to_page_or_total(memories):
    e = memories
    item = e.seed("expired", "old preference").model_copy(update={"expires_at": 1})
    e.service.store.manager.add_user_memory(
        UserMemory(memory=item.model_dump_json(), memory_id=item.id),
        user_id=e.service.store.owner(e.scope(), "user"),
    )
    assert get(e, limit=1).json() == {"memories": [], "total": 0, "limit": 1, "offset": 0}


@pytest.mark.parametrize("change,expected", [("token", 401), ("active", 401), ("role", 404)])
def test_revocation_during_capture_prevents_memory_write(memories, monkeypatch, change, expected):
    e = memories
    original = e.service.capture.extract

    async def delayed(self, scope, message):
        candidates = await original(scope, message)
        if change == "token":
            principal = e.auth.authenticate(e.headers["alice"]["Authorization"].split()[1])
            e.auth.revoke_token(principal.credential_id)
        elif change == "active":
            e.auth.set_active("alice", False)
        else:
            e.auth.set_roles("alice", "default", [])
        return candidates

    monkeypatch.setattr("devpilot.memory.policies.MemoryCapture.extract", delayed)
    response = e.client.post(
        "/devpilot/memories/capture",
        headers=e.headers["alice"],
        json={"project_id": "default", "message": "报告使用 JSON"},
    )
    assert response.status_code == expected
    assert e.service.store.list(e.scope()) == []


def test_memory_crud_persists_after_restart_and_recall_observes_edit_and_delete(memories):
    import asyncio

    e = memories
    captured = e.client.post(
        "/devpilot/memories",
        headers=e.headers["alice"],
        json={"project_id": "default", "message": "报告使用 JSON，项目使用 FastAPI"},
    )
    assert captured.status_code == 200
    records = captured.json()["memories"]
    preference = next(item for item in records if item["scope"] == "user")
    fact = next(item for item in records if item["scope"] == "project")
    assert get(e, user="bob", limit=1).json()["total"] == 0
    assert get(e, project_id="other", scope="project", limit=1).json()["total"] == 0
    assert get(e, project_id="other", scope="user", limit=1).json()["total"] == 1
    assert get(e, user="reader", limit=1).status_code == 200
    assert get(e, user="approver", limit=1).status_code == 403
    for user, project in (("bob", "default"), ("alice", "other")):
        response = e.client.patch(
            f"/devpilot/memories/{fact['id']}",
            headers=e.headers[user],
            json={"project_id": project, "value": "Django"},
        )
        assert response.status_code == 404
        assert (
            e.client.delete(
                f"/devpilot/memories/{fact['id']}",
                headers=e.headers[user],
                params={"project_id": project},
            ).status_code
            == 404
        )
    assert (
        e.client.patch(
            f"/devpilot/memories/{preference['id']}",
            headers=e.headers["reader"],
            json={"value": "Markdown"},
        ).status_code
        == 403
    )
    edited = e.client.patch(
        f"/devpilot/memories/{preference['id']}",
        headers=e.headers["alice"],
        json={"project_id": "default", "value": "Markdown"},
    )
    assert edited.status_code == 200 and edited.json()["version"] == preference["version"] + 1
    assert edited.json()["source_quote"] == "Markdown"
    assert (
        e.client.post(
            "/devpilot/memories",
            headers=e.headers["alice"],
            json={"message": "记住 api_key=synthetic-sensitive"},
        ).status_code
        == 400
    )
    assert (
        e.client.patch(
            f"/devpilot/memories/{preference['id']}",
            headers=e.headers["alice"],
            json={"value": "password=synthetic-sensitive"},
        ).status_code
        == 400
    )
    with TestClient(create_app(e.cfg)) as fresh:
        page = fresh.get(
            "/devpilot/memories",
            headers=e.headers["alice"],
            params={"project_id": "default", "q": "Markdown", "limit": 1},
        )
        assert page.status_code == 200 and page.json()["total"] == 1
        current = next(
            item
            for item in asyncio.run(e.service.recall(e.scope(), "报告格式", limit=1))
            if item.key == "output_format"
        )
        assert current.value == "Markdown" and current.version == edited.json()["version"]
        deleted = fresh.delete(
            f"/devpilot/memories/{preference['id']}",
            headers=e.headers["alice"],
            params={"project_id": "default"},
        )
        assert deleted.status_code == 200 and deleted.json() == {"deleted": True}
        assert (
            fresh.delete(
                f"/devpilot/memories/{fact['id']}",
                headers=e.headers["alice"],
                params={"project_id": "default"},
            ).status_code
            == 200
        )
    with TestClient(create_app(e.cfg)) as restarted:
        remaining = restarted.get(
            "/devpilot/memories",
            headers=e.headers["alice"],
            params={"project_id": "default", "limit": 20},
        )
        assert remaining.json() == {"memories": [], "total": 0, "limit": 20, "offset": 0}
        assert asyncio.run(e.service.recall(e.scope(), "报告格式")) == []
    if path := os.environ.get("DEVPILOT_MEMORY_EVIDENCE"):
        Path(path).write_text(
            json.dumps(
                {
                    "mode": "isolated real ASGI apps and SQLite, explicit literal capture and Mock configuration",
                    "paid_model_calls": 0,
                    "github_writes": 0,
                    "capture": captured.json(),
                    "updated": edited.json(),
                    "restarted_page": page.json(),
                    "deleted": deleted.json(),
                    "restarted_empty_page": remaining.json(),
                    "p3_quality_status": "not_passed",
                    "browser_acceptance": "pending frontend conversation",
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


@pytest.mark.parametrize("operation", ["read", "edit", "delete"])
def test_revocation_after_memory_lookup_blocks_return_or_mutation(memories, monkeypatch, operation):
    from devpilot.memory.store import MemoryStore

    e = memories
    item = e.seed("output_format", "JSON")
    original = MemoryStore.list

    def revoked(self, scope, kind=None):
        records = original(self, scope, kind)
        e.auth.set_roles("alice", "default", [])
        return records

    with monkeypatch.context() as patch:
        patch.setattr(MemoryStore, "list", revoked)
        if operation == "read":
            response = get(e, limit=1)
        elif operation == "edit":
            response = e.client.patch(
                f"/devpilot/memories/{item.id}",
                headers=e.headers["alice"],
                json={"value": "Markdown"},
            )
        else:
            response = e.client.delete(f"/devpilot/memories/{item.id}", headers=e.headers["alice"])
        assert response.status_code == 404
        assert "JSON" not in response.text
    current = e.service.store.list(e.scope())
    assert len(current) == 1 and current[0].value == "JSON" and current[0].version == item.version


@pytest.mark.parametrize("operation", ["capture", "edit", "delete"])
def test_store_internal_lookup_revocation_prevents_mutation(memories, monkeypatch, operation):
    from devpilot.memory.store import MemoryStore

    e = memories
    item = e.seed("output_format", "Markdown")
    original = MemoryStore.list
    lookups = 0

    def revoked(self, scope, kind=None):
        nonlocal lookups
        records = original(self, scope, kind)
        lookups += 1
        if lookups == (1 if operation == "capture" else 2):
            e.auth.set_roles("alice", "default", [])
        return records

    with monkeypatch.context() as patch:
        patch.setattr(MemoryStore, "list", revoked)
        if operation == "capture":
            response = e.client.post(
                "/devpilot/memories", headers=e.headers["alice"], json={"message": "报告使用 JSON"}
            )
        elif operation == "edit":
            response = e.client.patch(
                f"/devpilot/memories/{item.id}", headers=e.headers["alice"], json={"value": "JSON"}
            )
        else:
            response = e.client.delete(f"/devpilot/memories/{item.id}", headers=e.headers["alice"])
        assert response.status_code == 404
    current = e.service.store.list(e.scope())
    assert (
        len(current) == 1 and current[0].value == "Markdown" and current[0].version == item.version
    )
