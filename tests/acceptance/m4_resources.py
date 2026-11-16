"""Compact product/resource acceptance against the isolated real service deployment."""

import argparse
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    assert args.project.startswith("devpilot-m1-")
    private = ROOT / "deploy/m1/runtime"
    secret = json.loads((private / "credentials.json").read_text())
    checks = {}
    suffix = uuid.uuid4().hex[:10]
    project = "m4-" + suffix
    tenant = "m4-tenant-" + suffix
    viewer, other = uuid.uuid4().hex + uuid.uuid4().hex, uuid.uuid4().hex + uuid.uuid4().hex
    compose = ["docker", "compose", "-f", "deploy/docker-compose.yml", "-p", args.project]

    def run(command, **kw):
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, timeout=120, **kw
        )
        if result.returncode:
            (private / "m4-command-failure.log").write_text(result.stdout + result.stderr)
            raise AssertionError("Service command failed")
        return result.stdout.strip()

    def sql(query):
        return run(
            [
                "docker",
                "exec",
                args.project + "-mysql-1",
                "sh",
                "-c",
                'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql -uroot -N --raw -e "$1"',
                "sh",
                query,
            ]
        )

    def literal(value):
        return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"

    def api(path, body=None, *, method=None, token=None, key=None, expected=200):
        request = urllib.request.Request(
            "http://127.0.0.1:38080/api/v1" + path,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={
                "Authorization": "Bearer " + (token or secret["access_token"]),
                "Content-Type": "application/json",
                "Idempotency-Key": key or uuid.uuid4().hex,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, raw = error.code, error.read()
        result = json.loads(raw) if raw else {}
        assert status == expected, (path, status, result)
        return result

    def wait(check, seconds=120):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            value = check()
            if value:
                return value
            time.sleep(0.5)
        raise AssertionError("Resource task timeout")

    def done(job):
        return wait(
            lambda: (
                r
                if (r := api("/knowledge/jobs/" + job["job_id"]))["status"]
                in ("SUCCEEDED", "FAILED")
                else None
            )
        )

    def mark(name):
        checks[name] = True
        (private / "m4-verification.json").write_text(
            json.dumps(
                {"checks": checks, "project_id": project, "foreign_tenant": tenant}, indent=2
            )
            + "\n"
        )
        print("PASS " + name, flush=True)

    user = api("/me")["user_id"]
    sql(f"""INSERT INTO devpilot_control.project(tenant_id,project_id,config_version,knowledge_version) SELECT 'local',{literal(project)},config_version,knowledge_version FROM devpilot_control.project WHERE tenant_id='local' AND project_id='devpilot';
        INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) SELECT 'local',{literal(project)},user_id,'ADMIN' FROM devpilot_control.app_user WHERE tenant_id='local' AND user_id={literal(user)};
        INSERT INTO devpilot_control.app_user VALUES ('local',{literal("viewer-" + suffix)},true);
        INSERT INTO devpilot_control.access_credential(credential_id,tenant_id,user_id,token_hash) VALUES ({literal("cred-viewer-" + suffix)},'local',{literal("viewer-" + suffix)},{literal(hashlib.sha256(viewer.encode()).hexdigest())});
        INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ('local',{literal(project)},{literal("viewer-" + suffix)},'READER');
        INSERT INTO devpilot_control.tenant VALUES ({literal(tenant)},true);
        INSERT INTO devpilot_control.app_user VALUES ({literal(tenant)},{literal(user)},true);
        INSERT INTO devpilot_control.access_credential(credential_id,tenant_id,user_id,token_hash) VALUES ({literal("cred-other-" + suffix)},{literal(tenant)},{literal(user)},{literal(hashlib.sha256(other.encode()).hexdigest())});
        INSERT INTO devpilot_control.project(tenant_id,project_id,config_version,knowledge_version) SELECT {literal(tenant)},{literal(project)},config_version,knowledge_version FROM devpilot_control.project WHERE tenant_id='local' AND project_id='devpilot';
        INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ({literal(tenant)},{literal(project)},{literal(user)},'ADMIN');""")
    seed = """import json,os,shutil,sys
from pathlib import Path
from devpilot_engine.analysis.scope import digest
from devpilot_engine.storage.database import database
project,tenant=sys.argv[1:]
with database() as c,c.cursor() as q:
 q.execute("SELECT * FROM m3_runtime WHERE tenant_id='local' AND project_id='devpilot' ORDER BY config_version DESC LIMIT 1");base=q.fetchone();record=json.loads(base['settings_json'])
 for t in ['local',tenant]:
  root=Path('/var/lib/devpilot')/digest([t,project]);root.mkdir(exist_ok=True)
  clone=dict(record)
  for field in ['workspace','docs','vectors']:
   path=root/field;shutil.copytree(record[field],path,dirs_exist_ok=True);clone[field]=str(path)
  catalog=Path(clone['vectors'])/'project-documents.json';entries=json.loads(catalog.read_text())
  for e in entries:e['project_id']=digest([t,project])
  catalog.write_text(json.dumps(entries))
  q.execute('INSERT INTO m3_runtime VALUES (%s,%s,%s,%s,%s,true)',(t,project,base['config_version'],base['knowledge_version'],json.dumps(clone)))
  for e in entries:q.execute('INSERT INTO m3_document VALUES (%s,%s,%s,%s,true)',(t,project,e['source'],e['content_hash']))
 c.commit()
print('Fixture projects initialized')
"""
    run(
        [
            "docker",
            "exec",
            "-i",
            args.project + "-resource-worker-1",
            "python",
            "-c",
            seed,
            project,
            tenant,
        ]
    )
    query = "?project_id=" + project
    try:
        assert api("/knowledge/documents" + query)["total"] >= 1
        base_version = api("/knowledge/index" + query)["config_version"]
        doc = {
            "project_id": project,
            "filename": "m4-evidence.md",
            "content": "# M4 资源验收\n专用词 星河灯塔M4，Java控制面管理知识发布。",
        }
        key = "m4-upload-" + suffix
        upload = api("/knowledge/documents", doc, key=key, expected=202)
        replay = api("/knowledge/documents", doc, key=key, expected=202)
        assert upload["job_id"] == replay["job_id"]
        api("/knowledge/documents", {**doc, "content": "changed"}, key=key, expected=409)
        assert done(upload)["status"] == "SUCCEEDED"
        assert api("/knowledge/index" + query)["config_version"] == base_version + 1
        assert api("/knowledge/documents/m4-evidence.md" + query)["content"] == doc["content"]
        hits = api("/knowledge/search", {"project_id": project, "query": "星河灯塔M4"})
        assert any(x["source"] == doc["filename"] for x in hits["items"])
        assert api("/knowledge/documents" + query, token=other)["total"] == 1
        api("/knowledge/documents/m4-evidence.md" + query, token=other, expected=404)
        api("/knowledge/documents", {**doc, "filename": "reader.md"}, token=viewer, expected=403)
        api("/knowledge/documents", {**doc, "filename": "../escape.md"}, expected=422)
        api(
            "/knowledge/documents",
            {**doc, "filename": "extra.md", "model_api_key": "not-allowed"},
            expected=422,
        )
        mark("immutable_upload_publish_retrieve_idempotency_and_tenant_isolation")

        memory = {
            "project_id": project,
            "request_id": "memory-" + suffix,
            "kind": "project_fact",
            "key": "m4-" + suffix,
            "value": "FastAPI",
            "scope": "project",
            "source_quote": "项目使用FastAPI",
        }
        first = api("/memory", memory)
        assert api("/memory", memory)["id"] == first["id"]
        assert not api("/memory" + query, token=other)["items"]
        updated = api(
            "/memory/" + first["id"],
            {
                **memory,
                "request_id": "update-" + suffix,
                "value": "Spring Boot",
                "expected_version": first["version"],
            },
            method="PUT",
        )
        api(
            "/memory/" + first["id"],
            {**memory, "request_id": "stale-" + suffix, "expected_version": first["version"]},
            method="PUT",
            expected=409,
        )
        api(
            "/memory/" + first["id"],
            {
                "project_id": project,
                "request_id": "delete-" + suffix,
                "expected_version": updated["version"],
            },
            method="DELETE",
        )
        assert not any(item["id"] == first["id"] for item in api("/memory" + query)["items"])
        mark("memory_request_replay_owner_scope_version_update_and_tombstone")

        found = api("/mcp/servers/project-readonly/tools" + query)
        assert found["status"] == "ok" and found["tool_count"] == 6
        api(
            "/mcp/servers/project-readonly/check",
            {"project_id": project},
            token=viewer,
            expected=403,
        )
        assert api("/mcp/servers" + query)["servers"][0]["last_check"]["status"] == "ok"
        assert api("/tasks" + query)["total"] == 0
        assert api("/conversations" + query)["total"] == 0
        assert api("/insights" + query)["usage"]["input_tokens"] is None
        assert api("/me")["capabilities"]["github_writer"] is False
        mark("real_stdio_discovery_persisted_checks_product_queries_and_unknown_usage")

        # Corrupt only this fixture's SQL blob; active immutable files remain untouched.
        sql(
            f"UPDATE devpilot_engine.m4_document_blob SET content='corrupt' WHERE tenant_id='local' AND project_id={literal(project)} AND filename='m4-evidence.md'"
        )
        before = api("/knowledge/index" + query)
        failed = api("/knowledge/reindex", {"project_id": project}, expected=202)
        assert done(failed)["status"] == "FAILED"
        assert api("/knowledge/index" + query)["config_version"] == before["config_version"]
        assert any(
            x["source"] == doc["filename"]
            for x in api("/knowledge/search", {"project_id": project, "query": "星河灯塔M4"})[
                "items"
            ]
        )
        sql(
            f"UPDATE devpilot_engine.m4_document_blob SET content={literal(doc['content'])} WHERE tenant_id='local' AND project_id={literal(project)} AND filename='m4-evidence.md'"
        )
        mark("failed_index_build_keeps_old_published_generation")

        run(compose + ["stop", "-t", "1", "agent-worker", "resource-worker"])
        task = api("/tasks", {"project_id": project, "message": "根据知识库概述架构"}, expected=202)
        deleted = api("/knowledge/documents/m4-evidence.md" + query, method="DELETE", expected=202)
        api("/tasks", {"project_id": project, "message": "blocked"}, expected=409)
        assert (
            sql(
                f"SELECT COUNT(*) FROM devpilot_control.execution_grant WHERE execution_id={literal(task['execution_id'])} AND revoked"
            )
            == "1"
        )
        assert not any(
            d["filename"] == doc["filename"]
            for d in api("/knowledge/documents" + query)["documents"]
        )
        run(compose + ["start", "resource-worker"])
        assert done(deleted)["status"] == "SUCCEEDED"
        assert not any(
            x["source"] == doc["filename"]
            for x in api("/knowledge/search", {"project_id": project, "query": "星河灯塔M4"})[
                "items"
            ]
        )
        sql(
            f"UPDATE devpilot_control.project_membership SET enabled=false,auth_version=auth_version+1 WHERE tenant_id='local' AND project_id={literal(project)} AND user_id={literal('viewer-' + suffix)}"
        )
        api("/knowledge/documents" + query, token=viewer, expected=404)
        mark("committed_delete_revokes_old_execution_blocks_new_then_publishes_and_revocation")
        run(compose + ["start", "agent-worker"])
        analysis = api(
            "/tasks",
            {"project_id": project, "message": "结合项目文档分析最近提交和未解决Issue"},
            expected=202,
        )
        finished = wait(
            lambda: (
                r
                if (r := api("/tasks/" + analysis["task_id"]))["lifecycle"]
                in ("SUCCEEDED", "FAILED", "CANCELLED")
                else None
            )
        )
        assert finished["lifecycle"] == "SUCCEEDED", finished
        calls = api("/mcp/calls" + query + "&task_id=" + analysis["task_id"])
        assert calls["total"] > 0 and all(
            item["task_id"] == analysis["task_id"] for item in calls["items"]
        )
        assert (
            api("/mcp/calls" + query + "&task_id=" + analysis["task_id"], token=other)["total"] == 0
        )
        assert api("/tasks" + query + "&session_id=" + analysis["session_id"])["total"] == 1
        assert api("/conversations" + query)["total"] >= 1
        assert api("/insights" + query)["totals"]["tasks"] >= 2
        episode = next(
            item
            for item in api("/memory" + query + "&limit=100")["items"]
            if item["kind"] == "task_episode"
        )
        api(
            "/memory/" + episode["id"],
            {
                "project_id": project,
                "request_id": "episode-delete-" + suffix,
                "expected_version": episode["version"],
            },
            method="DELETE",
            expected=422,
        )
        mark("real_agno_task_projects_terminal_mcp_history_and_conversation_queries")
    finally:
        run(compose + ["start", "agent-worker", "resource-worker"])
    print(json.dumps({"checks": checks, "project_id": project}), flush=True)


if __name__ == "__main__":
    main()
