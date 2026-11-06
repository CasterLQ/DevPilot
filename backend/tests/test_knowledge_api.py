import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from devpilot.config import Settings
from devpilot.main import create_app


@pytest.fixture
def resources(tmp_path):
    projects = tmp_path / "projects.json"
    projects.write_text(
        json.dumps(
            [
                {
                    "project_id": "other",
                    "workspace_root": "other/workspace",
                    "knowledge_dir": "other/docs",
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
        database_url="sqlite:///" + (tmp_path / "knowledge.db").as_posix(),
        workspace_root=tmp_path / "workspace",
        knowledge_dir=tmp_path / "docs",
        vector_dir=tmp_path / "vectors",
        projects_file=projects,
    )
    app = create_app(cfg)
    auth = app.state.auth_service
    headers = {}
    for user, role in (
        ("alice", "developer"),
        ("bob", "developer"),
        ("viewer", "viewer"),
        ("approver", "approver"),
    ):
        auth.create_user(user)
        for project in ("default", "other"):
            auth.set_roles(user, project, [role])
        headers[user] = {"Authorization": "Bearer " + auth.issue_token(user)}
    with TestClient(app) as client:
        yield SimpleNamespace(cfg=cfg, client=client, auth=auth, headers=headers, app=app)


def upload(
    e,
    filename="retry.md",
    content="# Retry timeout\n请求超时最多重试三次。",
    project="default",
    user="alice",
):
    return e.client.post(
        "/devpilot/knowledge/documents",
        headers=e.headers[user],
        json={"project_id": project, "filename": filename, "content": content},
    )


def index(e, project="default", user="alice"):
    return e.client.post(
        "/devpilot/knowledge/reindex", headers=e.headers[user], json={"project_id": project}
    )


def search(e, query="请求超时重试三次 retry timeout", project="default", user="alice"):
    return e.client.post(
        "/devpilot/knowledge/search",
        headers=e.headers[user],
        json={"project_id": project, "query": query},
    )


def documents(e, project="default", user="alice", **params):
    return e.client.get(
        "/devpilot/knowledge/documents",
        headers=e.headers[user],
        params={"project_id": project, **params},
    )


def test_upload_reindex_real_search_restart_delete_and_empty_reindex(resources):
    e = resources
    response = upload(e)
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "unindexed" and created["filename"] == "retry.md"
    assert documents(e).json()["total"] == 1
    assert search(e).json()["results"] == []
    indexed = index(e)
    assert indexed.status_code == 200, indexed.text
    assert (
        indexed.json()["job"]["status"] == "succeeded"
        and indexed.json()["job"]["document_count"] == 1
    )
    hits = search(e)
    assert hits.status_code == 200 and hits.json()["results"]
    hit = hits.json()["results"][0]
    assert hit["project_id"] == "default" and hit["source"] == "retry.md"
    assert hit["content_hash"] == created["content_hash"] and "三次" in hit["content"]
    assert documents(e).json()["documents"][0]["status"] == "indexed"
    with TestClient(create_app(e.cfg)) as fresh:
        status = fresh.get(
            "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
        )
        assert status.json()["job"]["job_id"] == indexed.json()["job"]["job_id"]
        assert status.json()["index_status"] == "ready"
        deleted = fresh.delete(
            f"/devpilot/knowledge/documents/{created['id']}",
            params={"project_id": "default"},
            headers=e.headers["alice"],
        )
        assert deleted.status_code == 200 and deleted.json()["deleted"]
    assert documents(e).json()["total"] == 0
    assert search(e).json()["results"] == []
    empty_index = index(e).json()
    assert empty_index["job"]["document_count"] == 0
    if target := os.environ.get("DEVPILOT_KNOWLEDGE_EVIDENCE"):
        Path(target).write_text(
            json.dumps(
                {
                    "mode": "real isolated ASGI app, SQLite jobs, FastEmbed/LanceDB local retrieval",
                    "paid_model_calls": 0,
                    "github_writes": 0,
                    "uploaded": created,
                    "indexed": indexed.json(),
                    "search": hits.json(),
                    "restarted_state": status.json(),
                    "deleted": deleted.json(),
                    "empty_index": empty_index,
                    "p3_quality_status": "not_passed",
                    "browser_acceptance": "pending frontend conversation",
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


@pytest.mark.parametrize(
    "name",
    [
        "../escape.md",
        "C:escape.md",
        "nested/a.md",
        "a.md:stream.txt",
        ".hidden.md",
        "CON.md",
        "file.pdf",
        "trailing .txt ",
        "a\\b.txt",
    ],
)
def test_unsafe_upload_names_are_rejected(resources, name):
    assert upload(resources, filename=name).status_code == 400


def test_utf8_byte_limit_and_duplicate_preserve_original(resources):
    e = resources
    assert upload(e, content="中" * 21846).status_code == 413
    assert upload(e, content="a" * 65536).status_code == 201
    assert upload(e, content="replacement").status_code == 409
    assert (e.cfg.knowledge_dir / "retry.md").read_text(encoding="utf-8") == "a" * 65536
    assert e.client.post(
        "/devpilot/knowledge/documents",
        headers={**e.headers["alice"], "Content-Type": "application/json"},
        content=json.dumps(
            {"project_id": "default", "filename": "unicode.txt", "content": "\ud800"}
        ),
    ).status_code in {400, 422}


def test_project_shared_documents_roles_isolation_and_literal_pages(resources):
    e = resources
    first = upload(e, filename="same.md", content="same default content").json()
    assert "id" in first
    second = upload(e, filename="same.md", content="same other content", project="other").json()
    assert first["id"] != second["id"]
    assert documents(e, user="bob").json()["total"] == 1
    assert upload(e, filename="read-only.md", user="viewer").status_code == 403
    assert documents(e, user="viewer").status_code == 200
    assert documents(e, user="approver").status_code == 403
    assert (
        e.client.delete(
            f"/devpilot/knowledge/documents/{first['id']}",
            params={"project_id": "other"},
            headers=e.headers["alice"],
        ).status_code
        == 404
    )
    assert documents(e, project="unregistered").status_code == 404
    assert documents(e, q="%_").json()["total"] == 0
    assert upload(e, filename="z.txt").status_code == 201
    page = documents(e, limit=1, offset=1).json()
    assert page["total"] == 2 and len(page["documents"]) == 1 and page["offset"] == 1
    assert documents(e, limit=1, offset=10).json()["documents"] == []
    e.auth.set_roles("alice", "default", [])
    assert documents(e).status_code == 404
    assert e.client.get("/devpilot/knowledge/documents?project_id=default").status_code == 401


def test_existing_symlink_is_not_listed_indexed_or_overwritten(resources):
    e = resources
    e.cfg.knowledge_dir.mkdir(parents=True, exist_ok=True)
    target = e.cfg.knowledge_dir / "target.md"
    target.write_text("safe original", encoding="utf-8")
    link = e.cfg.knowledge_dir / "link.md"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("Host symlink privileges unavailable")
    assert documents(e).json()["total"] == 1
    assert upload(e, filename="link.md").status_code in {400, 409}
    assert target.read_text(encoding="utf-8") == "safe original"


def test_index_failure_is_persistent_and_search_fails_closed(resources, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    e = resources
    assert upload(e).status_code == 201

    def failed(self, authorize=None):
        raise RuntimeError("synthetic-private-index-error")

    monkeypatch.setattr(ProjectKnowledge, "_reindex", failed)
    result = index(e)
    assert result.status_code == 503 and "synthetic-private" not in result.text
    state = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
    ).json()
    assert state["job"]["status"] == "failed" and state["index_status"] == "failed"
    assert search(e).status_code == 503
    with TestClient(create_app(e.cfg)) as fresh:
        assert (
            fresh.get(
                "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
            ).json()["job"]["status"]
            == "failed"
        )


def test_index_lock_blocks_same_project_and_allows_another_project(resources, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    e = resources
    assert upload(e).status_code == 201
    entered, release = threading.Event(), threading.Event()
    original = ProjectKnowledge._reindex

    def paused(self, authorize=None):
        entered.set()
        assert release.wait(30)
        return original(self, authorize)

    monkeypatch.setattr(ProjectKnowledge, "_reindex", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(index, e)
        try:
            assert entered.wait(15)
            assert documents(e).status_code == 409
            assert search(e).status_code == 409
            assert upload(e, filename="busy.md").status_code == 409
            assert upload(e, project="other").status_code == 201
            state = e.client.get(
                "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
            ).json()
            assert state["job"]["status"] == "running" and state["index_status"] == "indexing"
        finally:
            release.set()
        assert pending.result(timeout=30).status_code == 200


def test_orphan_job_recovered_as_interrupted(resources):
    e = resources
    assert upload(e).status_code == 201
    from devpilot.knowledge_control import write_index_state

    with sqlite3.connect(e.cfg.db_file) as conn:
        conn.execute(
            "INSERT INTO dp_knowledge_jobs VALUES (?,?,?,?,?,?,?,?,?)",
            ("orphan", "default", "alice", "running", time.time(), None, 0, None, "[]"),
        )
    write_index_state(e.cfg.vector_dir, {"status": "indexing", "job_id": "orphan"})
    result = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
    ).json()
    assert (
        result["job"]["status"] == "interrupted"
        and result["job"]["error_code"] == "index_interrupted"
    )
    assert result["index_status"] == "failed"
    assert search(e).status_code == 503


def test_registry_rejects_overlapping_knowledge_roots(tmp_path):
    from devpilot.projects import ProjectRegistry

    path = tmp_path / "projects.json"
    path.write_text(
        json.dumps(
            [
                {
                    "project_id": "other",
                    "workspace_root": "workspace",
                    "knowledge_dir": "docs/child",
                    "vector_dir": "other-vectors",
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="knowledge"):
        ProjectRegistry(
            Settings(
                _env_file=None,
                knowledge_dir=tmp_path / "docs",
                vector_dir=tmp_path / "vectors",
                projects_file=path,
            )
        )


def test_knowledge_lock_is_shared_by_separate_processes(resources):
    e = resources
    assert upload(e).status_code == 201
    code = "from devpilot.knowledge_control import knowledge_lock; import sys;\nwith knowledge_lock(sys.argv[1]):\n print('locked',flush=True)\n sys.stdin.readline()"
    child = subprocess.Popen(
        [sys.executable, "-c", code, str(e.cfg.vector_dir)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(child.stdout.readline).result(timeout=10).strip() == "locked"
        assert documents(e).status_code == 409
        assert upload(e, filename="other.md").status_code == 409
    finally:
        child.communicate("release\n", timeout=10)
    assert child.returncode == 0
    assert documents(e).status_code == 200


def test_silent_vector_insert_cannot_be_reported_as_indexed(resources, monkeypatch):
    from agno.knowledge.knowledge import Knowledge

    e = resources
    assert upload(e).status_code == 201
    monkeypatch.setattr(Knowledge, "insert", lambda *args, **kwargs: None)
    assert index(e).status_code == 503
    state = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
    ).json()
    assert state["job"]["status"] == "failed"
    assert documents(e).json()["documents"][0]["status"] == "index_failed"


def test_file_walk_prunes_junctions_without_following_them(resources, monkeypatch):
    e = resources
    assert upload(e).status_code == 201
    junction = e.cfg.knowledge_dir / "junction"
    junction.mkdir()
    (junction / "hidden.md").write_text("synthetic junction target", encoding="utf-8")
    original = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda self: self == junction or original(self))
    assert documents(e).json()["total"] == 1
    assert index(e).json()["job"]["document_count"] == 1


def test_orphan_job_does_not_invalidate_a_newer_cli_index(resources):
    from devpilot.knowledge_control import write_index_state

    e = resources
    assert upload(e).status_code == 201
    with sqlite3.connect(e.cfg.db_file) as conn:
        conn.execute(
            "INSERT INTO dp_knowledge_jobs VALUES (?,?,?,?,?,?,?,?,?)",
            ("old-job", "default", "alice", "running", time.time(), None, 0, None, "[]"),
        )
    write_index_state(
        e.cfg.vector_dir, {"status": "ready", "job_id": "new-cli-generation", "document_count": 1}
    )
    result = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
    ).json()
    assert result["job"]["status"] == "interrupted"
    assert result["index_status"] == "ready"


def test_existing_rag_instance_reads_new_dense_generation(tmp_path):
    from devpilot.knowledge import ProjectKnowledge

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "old.md").write_text("Original retry policy", encoding="utf-8")
    existing = ProjectKnowledge(docs, tmp_path / "vectors", min_score=-1)
    assert existing.reindex() == 1
    (docs / "new.md").write_text("New database transaction policy", encoding="utf-8")
    assert ProjectKnowledge(docs, tmp_path / "vectors").reindex() == 2
    # One-character query has no lexical terms, so this tests the dense table handle.
    assert "new.md" in {item["source"] for item in existing.search("x")}


def test_windows_device_alias_is_rejected_without_opening_it():
    from fastapi import HTTPException

    from devpilot.knowledge_resources import KnowledgeResources

    with pytest.raises(HTTPException) as error:
        KnowledgeResources._filename("COM\u00b9.md")
    assert error.value.status_code == 400


def test_duplicate_upload_preserves_ready_index_and_job(resources):
    e = resources
    assert upload(e).status_code == 201
    assert index(e).status_code == 200
    before = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
    ).json()
    assert before["index_status"] == "ready"
    marker = (e.cfg.vector_dir / ".index-state.json").read_bytes()
    original = (e.cfg.knowledge_dir / "retry.md").read_bytes()

    assert upload(e, content="replacement rejected by filename conflict").status_code == 409

    after = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
    ).json()
    assert after == before
    assert (e.cfg.vector_dir / ".index-state.json").read_bytes() == marker
    assert (e.cfg.knowledge_dir / "retry.md").read_bytes() == original
    assert documents(e).json()["documents"][0]["status"] == "indexed"
    assert search(e).json()["results"]


def test_app_and_rag_can_start_while_index_lock_is_held(resources):
    from devpilot.knowledge import ProjectKnowledge
    from devpilot.knowledge_control import knowledge_lock

    e = resources
    assert upload(e).status_code == 201
    with knowledge_lock(e.cfg.vector_dir):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fresh_app = pool.submit(create_app, e.cfg).result(timeout=15)
            lazy = pool.submit(ProjectKnowledge, e.cfg.knowledge_dir, e.cfg.vector_dir).result(
                timeout=15
            )
        with TestClient(fresh_app) as fresh:
            assert fresh.get("/health").status_code == 200
            assert (
                fresh.get(
                    "/devpilot/knowledge/documents?project_id=default", headers=e.headers["alice"]
                ).status_code
                == 409
            )
    assert lazy.reindex() == 1
    assert lazy.search("请求超时重试三次")


def test_ready_marker_repairs_running_job_after_result_commit_gap(resources):
    e = resources
    assert upload(e).status_code == 201
    completed = index(e).json()["job"]
    with sqlite3.connect(e.cfg.db_file) as conn:
        conn.execute(
            "UPDATE dp_knowledge_jobs SET status='running',finished_at=NULL WHERE job_id=?",
            (completed["job_id"],),
        )
    recovered = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["alice"]
    ).json()
    assert recovered["job"]["status"] == "succeeded"
    assert recovered["job"]["job_id"] == completed["job_id"]
    assert recovered["job"]["document_count"] == 1


def test_revoked_role_during_indexing_fails_job_closed(resources, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    e = resources
    assert upload(e).status_code == 201
    original = ProjectKnowledge._reindex

    def revoked(self, authorize=None):
        e.auth.set_roles("alice", "default", [])
        return original(self, authorize)

    monkeypatch.setattr(ProjectKnowledge, "_reindex", revoked)
    assert index(e).status_code == 404
    state = e.client.get(
        "/devpilot/knowledge/index?project_id=default", headers=e.headers["bob"]
    ).json()
    assert state["job"]["status"] == "failed" and state["index_status"] == "failed"
    assert search(e, user="bob").status_code == 503


def test_search_redacts_before_truncating_a_snippet(resources, monkeypatch):
    from devpilot.knowledge import ProjectKnowledge

    e = resources
    secret = "synthetic-fixture-secret"
    e.app.state.knowledge_resources.secrets = (secret,)
    monkeypatch.setattr(
        ProjectKnowledge,
        "search",
        lambda self, query: [
            {
                "source": "fixture.md",
                "content": "x" * 1994 + secret,
                "project_id": "default",
                "content_hash": "0" * 64,
                "evidence_id": "knowledge:fixture",
                "score": 1.0,
            }
        ],
    )
    result = search(e).json()["results"][0]
    assert "synthe" not in result["content"]
    assert len(result["content"]) <= 2000 and result["truncated"]
