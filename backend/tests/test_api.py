from auth_helpers import AuthenticatedClient as TestClient

from devpilot.config import Settings
from devpilot.main import create_app


def test_agentos_serves_workflow_and_docs(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "api.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 200
        schema = client.get("/openapi.json").json()
        assert "/workflows/{workflow_id}/runs" in schema["paths"]
        assert client.get("/config").status_code == 200


def test_api_executes_analysis_with_persisted_business_output(tmp_path):
    from agno.db.base import SessionType
    from agno.db.sqlite import SqliteDb

    from devpilot.knowledge import ProjectKnowledge

    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "api.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )
    ProjectKnowledge(settings.knowledge_dir, settings.vector_dir).reindex()
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/workflows/devpilot-analysis/runs",
            data={
                "message": "分析仓库 issues 和提交，结合可靠性、安全、数据库文档",
                "user_id": "api-user",
                "session_id": "api-session",
                "stream": "false",
            },
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert len(data["content"]["issues"]) == 3
        assert data["content"]["documents"]
        assert data["content"]["trace"][-1] == "Reviewer"
    session = SqliteDb(db_file=str(settings.db_file)).get_session(
        data["session_id"], session_type=SessionType.WORKFLOW, user_id="api-user"
    )
    assert session and session.runs
