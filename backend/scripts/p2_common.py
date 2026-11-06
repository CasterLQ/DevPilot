"""Isolated acceptance state; no user's database or credentials are serialized."""

import json
import os
from pathlib import Path

from devpilot.config import Settings


def configuration(folder):
    config = json.loads((Path(folder) / "config.json").read_text(encoding="utf-8"))
    return Settings(
        _env_file=None,
        model_provider="mock",
        model_api_key="",
        model_base_url="",
        github_token="",
        github_write_token=os.environ.get("P2_WRITE_TOKEN", "fixture-write-token")
        if config["mode"] == "live"
        else "fixture-write-token",
        github_repository=config["repository"],
        projects_file=None,
        database_url="sqlite:///" + (Path(folder) / "state.db").as_posix(),
        workspace_root=Path(folder) / "workspace",
        knowledge_dir=Path(folder) / "docs",
        vector_dir=Path(folder) / "vectors",
    )


def seed(folder):
    from agno.run.base import RunStatus
    from agno.run.workflow import WorkflowRunOutput
    from agno.session.workflow import WorkflowSession

    from devpilot.auth.service import AuthService
    from devpilot.contracts import TaskScope
    from devpilot.observability import TraceSink

    settings = configuration(folder)
    auth = AuthService(settings.db_file)
    for user, project, roles in (
        ("requester", "default", ["developer"]),
        ("reviewer", "default", ["approver"]),
        ("viewer", "default", ["viewer"]),
        ("outsider", "other", ["developer"]),
    ):
        auth.create_user(user)
        auth.set_roles(user, project, roles)
    # Deterministic source for governance testing. Explicitly not real-model analysis.
    scope = TaskScope(
        user_id="requester", project_id="default", session_id="p2-source", task_id="p2-source"
    )
    sink = TraceSink(settings.db_file)
    sink.bind(scope)
    evidence = f"https://github.com/{settings.github_repository}"
    config = json.loads((Path(folder) / "config.json").read_text(encoding="utf-8"))
    report = {
        "outcome": "completed",
        "task_completed": True,
        "route": "repo_analysis",
        "repository_mode": "github",
        "repository": settings.github_repository,
        "task_id": scope.task_id,
        "project_id": "default",
        "review_rounds": 1,
        "issues": [
            {
                "title": "[DevPilot P2 acceptance] Governed Issue creation and recovery",
                "recommendation": "Acceptance demonstration only; no production defect is claimed. "
                "Verify human approval, one external Issue per operation, persistent recovery, "
                "and read-back confirmation. Run: " + config["execution_id"],
                "evidence": [evidence],
            }
        ],
        "evidence_catalog": {
            evidence: {"source": evidence, "mode": "controlled_governance_fixture"}
        },
        "documents": [],
        "commits": [],
    }
    run = WorkflowRunOutput(
        run_id=scope.task_id,
        session_id=scope.session_id,
        user_id=scope.user_id,
        status=RunStatus.completed,
        content=report,
    )
    sink.db.upsert_session(
        WorkflowSession(
            session_id=scope.session_id,
            user_id=scope.user_id,
            workflow_id="devpilot-analysis",
            runs=[run],
        )
    )
    sink.db.upsert_run(run, session_id=scope.session_id, user_id=scope.user_id)
    sink.finish(scope, report)
    return {
        "pid": os.getpid(),
        "source_task_id": scope.task_id,
        "source_mode": "controlled_governance_fixture",
    }
