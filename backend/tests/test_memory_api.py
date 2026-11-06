import json

from auth_helpers import AuthenticatedClient as TestClient

from devpilot.main import create_app


def test_memory_api_scope_filters_and_project_ownership(p14_settings, tmp_path):
    registry = tmp_path / "projects.json"
    registry.write_text(
        json.dumps(
            [
                dict(
                    project_id="other",
                    workspace_root="work-other",
                    knowledge_dir="docs-other",
                    vector_dir="vectors-other",
                )
            ]
        )
    )
    cfg = p14_settings.model_copy(update={"projects_file": registry})
    with TestClient(create_app(cfg)) as client:
        owner = dict(user_id="alice", project_id="default")
        created = client.post(
            "/devpilot/memories", json={**owner, "message": "报告使用 Markdown，项目使用 FastAPI"}
        )
        assert created.status_code == 200
        facts = created.json()["memories"]
        fact = next(item for item in facts if item["scope"] == "project")
        preference = next(item for item in facts if item["scope"] == "user")
        for level in ("user", "project"):
            items = client.get("/devpilot/memories", params={**owner, "scope": level}).json()[
                "memories"
            ]
            assert items and all(item["scope"] == level for item in items)
        for outsider in (
            dict(user_id="bob", project_id="default"),
            dict(user_id="alice", project_id="other"),
        ):
            assert (
                client.delete(f"/devpilot/memories/{fact['id']}", params=outsider).status_code
                == 404
            )
            assert (
                client.patch(
                    f"/devpilot/memories/{fact['id']}", json={**outsider, "value": "Django"}
                ).status_code
                == 404
            )
        other = client.get(
            "/devpilot/memories", params=dict(user_id="alice", project_id="other")
        ).json()["memories"]
        assert preference["id"] in {item["id"] for item in other}
        assert fact["id"] not in {item["id"] for item in other}
        assert (
            client.get("/devpilot/memories", params={**owner, "scope": "all-users"}).status_code
            == 422
        )


def test_memory_api_cannot_delete_task_episode(p14_settings):
    with TestClient(create_app(p14_settings)) as client:
        result = client.post("/devpilot/tasks", json=dict(user_id="alice", message="分析仓库"))
        assert result.status_code == 200
        from devpilot.contracts import TaskScope
        from devpilot.memory.service import MemoryService

        scope = TaskScope(
            user_id="alice", project_id="default", session_id="lookup", task_id="lookup"
        )
        episode = MemoryService(p14_settings).store.list(scope, "task_episode")[0]
        assert (
            client.delete(
                f"/devpilot/memories/{episode.id}", params=dict(user_id="alice")
            ).status_code
            == 404
        )
