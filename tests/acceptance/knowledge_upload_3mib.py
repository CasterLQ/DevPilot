"""VM acceptance: real BFF/Java/resource-worker/index, no model-provider calls."""

import argparse
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(command, **kwargs):
    return subprocess.check_output(command, text=True, **kwargs).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="devpilot-m1-20261116")
    parser.add_argument("--bff-base", default="")
    parser.add_argument("--origin", default="http://localhost:3000")
    args = parser.parse_args()
    credentials = json.loads((ROOT / "deploy/m1/runtime/credentials.json").read_text())
    prefix = args.project
    suffix = uuid.uuid4().hex[:10]
    project = "knowledge-fix-" + suffix
    evidence = {
        "project_id": project,
        "paid_model_calls": 0,
        "github_writes": 0,
        "checks": [],
    }
    cookie, csrf = "", ""

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *unused):
            return None

    def request(url, body=None, method=None, headers=None, expected=200):
        req = urllib.request.Request(
            url, data=body, method=method, headers=headers or {}
        )
        try:
            response = urllib.request.build_opener(NoRedirect).open(req, timeout=90)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status, raw, response_headers = (
                response.code,
                response.read(),
                response.headers,
            )
        assert status == expected, (status, expected, raw[:300])
        return raw, response_headers

    def api(path, value=None, *, method=None, key=None, expected=200):
        headers = {"Content-Type": "application/json", "Origin": args.origin}
        if args.bff_base:
            base = args.bff_base.rstrip("/") + "/api/proxy/v1"
            headers.update(Cookie=cookie, **{"X-CSRF-TOKEN": csrf})
        else:
            base = "http://127.0.0.1:38080/api/v1"
            headers["Authorization"] = "Bearer " + credentials["access_token"]
        if key:
            headers["Idempotency-Key"] = key
        raw, _ = request(
            base + path,
            None if value is None else json.dumps(value, ensure_ascii=False).encode(),
            method,
            headers,
            expected,
        )
        return json.loads(raw)

    def sql(statement):
        return run(
            [
                "docker",
                "exec",
                "-i",
                prefix + "-mysql-1",
                "sh",
                "-c",
                "MYSQL_PWD=$(cat /run/secrets/mysql_root_password) exec mysql -uroot -N -B",
            ],
            input=statement,
        )

    def memory():
        return json.loads(
            run(
                [
                    "docker",
                    "exec",
                    prefix + "-agent-engine-1",
                    "python",
                    "-c",
                    "import json;from pathlib import Path;p=Path('/sys/fs/cgroup');print(json.dumps({k:(p/k).read_text() for k in ['memory.current','memory.peak','memory.events']}))",
                ]
            )
        )

    def mark(name):
        evidence["checks"].append(name)
        print("PASS " + name, flush=True)

    def done(job):
        for attempt in range(300):
            current = api("/knowledge/jobs/" + job["job_id"])
            if current["status"] in {"SUCCEEDED", "FAILED"}:
                assert current["status"] == "SUCCEEDED", current
                return current
            if attempt % 15 == 0:
                print("WAIT " + job["action"] + " " + current["status"], flush=True)
            time.sleep(2)
        raise AssertionError("resource publication timed out")

    if args.bff_base:
        raw, headers = request(
            args.bff_base + "/api/session",
            urllib.parse.urlencode({"token": credentials["access_token"]}).encode(),
            "POST",
            {
                "Origin": args.origin,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            303,
        )
        assert headers["Location"].endswith("/dashboard"), headers["Location"]
        cookie = next(
            item.split(";", 1)[0]
            for item in headers.get_all("Set-Cookie", [])
            if item.startswith("SESSION=")
        )
        raw, _ = request(
            args.bff_base + "/api/session/csrf", headers={"Cookie": cookie}
        )
        csrf = json.loads(raw)["token"]
        mark("real_bff_login_and_csrf")
    user = api("/me")["user_id"]
    assert user == "operator"
    sql(f"""INSERT INTO devpilot_control.project(tenant_id,project_id,config_version,knowledge_version)
        SELECT 'local','{project}',config_version,knowledge_version FROM devpilot_control.project WHERE tenant_id='local' AND project_id='devpilot';
        INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ('local','{project}','operator','ADMIN');""")
    seed = """import json,shutil,sys
from pathlib import Path
from devpilot_engine.analysis.scope import digest
from devpilot_engine.storage.database import database
project=sys.argv[1]
with database() as c,c.cursor() as q:
 q.execute("SELECT * FROM m3_runtime WHERE tenant_id='local' AND project_id='devpilot' ORDER BY config_version DESC LIMIT 1");base=q.fetchone();record=json.loads(base['settings_json'])
 root=Path('/var/lib/devpilot')/digest(['local',project]);root.mkdir(exist_ok=True)
 for field in ['workspace','docs','vectors']:
  path=root/field;shutil.copytree(record[field],path);record[field]=str(path)
 catalog=Path(record['vectors'])/'project-documents.json';entries=json.loads(catalog.read_text())
 for e in entries:e['project_id']=digest(['local',project])
 catalog.write_text(json.dumps(entries))
 q.execute('INSERT INTO m3_runtime VALUES (%s,%s,%s,%s,%s,true)',('local',project,base['config_version'],base['knowledge_version'],json.dumps(record)))
 for e in entries:q.execute('INSERT INTO m3_document VALUES (%s,%s,%s,%s,true)',('local',project,e['source'],e['content_hash']))
 c.commit()
"""
    run(
        [
            "docker",
            "exec",
            "-i",
            prefix + "-resource-worker-1",
            "python",
            "-c",
            seed,
            project,
        ]
    )
    query = "?project_id=" + project
    filename = "upload-3mib-" + suffix + ".md"
    upload = None
    try:
        baseline = api("/knowledge/documents" + query)["total"]
        evidence["memory_before"] = memory()
        api(
            "/knowledge/documents",
            {"project_id": project, "filename": filename, "content": "a" * 3145729},
            key="oversize-" + suffix,
            expected=413,
        )
        mark("three_mib_plus_one_rejected")
        marker = "knowledge_cobalt_tail_" + suffix
        head, tail = "# 上传容量验收\r\n", "\n" + marker
        remaining = 3145728 - len((head + tail).encode())
        padding = 'Deployment "reference" \\\n'
        content = head + (padding * (remaining // len(padding) + 1))[:remaining] + tail
        assert len(content.encode()) == 3145728
        body = {"project_id": project, "filename": filename, "content": content}
        started = time.monotonic()
        upload = api("/knowledge/documents", body, key="upload-" + suffix, expected=202)
        assert (
            api("/knowledge/documents", body, key="upload-" + suffix, expected=202)[
                "job_id"
            ]
            == upload["job_id"]
        )
        api(
            "/knowledge/documents",
            {**body, "content": content[:-1]},
            key="upload-" + suffix,
            expected=409,
        )
        done(upload)
        evidence.update(
            upload_job_id=upload["job_id"],
            bytes=3145728,
            publication_seconds=round(time.monotonic() - started, 2),
        )
        mark("three_mib_bff_upload_publish_and_idempotency")
        original = api("/knowledge/documents/" + filename + query)
        assert original["content"] == content
        assert original["content_hash"] == hashlib.sha256(content.encode()).hexdigest()
        mark("full_original_roundtrip_and_hash")

        def search(_):
            results = api(
                "/knowledge/search", {"project_id": project, "query": marker}
            )["items"]
            hit = next(item for item in results if item["source"] == filename)
            assert marker in hit["content"] and len(hit["content"]) <= 4000
            assert (
                hit["content"] in content
                and hit["content_hash"] == original["content_hash"]
            )
            return hit["evidence_id"]

        for iteration in range(6):
            search(iteration)
        mark("six_repeated_tail_searches_with_bounded_verified_evidence")
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(search, range(4)))
        assert len(set(ids)) == 1
        mark("four_concurrent_searches")
        evidence["memory_after"] = memory()
        state = json.loads(
            run(
                [
                    "docker",
                    "inspect",
                    prefix + "-agent-engine-1",
                    "--format",
                    "{{json .State}} ",
                ]
            )
        )
        assert state["Running"] and not state["OOMKilled"]
        assert "oom_kill 0" in evidence["memory_after"]["memory.events"]
        evidence["engine_state"] = {
            k: state[k] for k in ["Status", "OOMKilled", "ExitCode"]
        }
        mark("engine_alive_no_oom")
    finally:
        if upload:
            done(upload)
            deletion = api(
                "/knowledge/documents/" + filename + query,
                method="DELETE",
                key="cleanup-" + suffix,
                expected=202,
            )
            done(deletion)
            assert api("/knowledge/documents" + query)["total"] == baseline
            assert not api("/knowledge/index" + query)["blocked"]
            evidence["delete_job_id"] = deletion["job_id"]
        sql(
            f"UPDATE devpilot_control.project SET enabled=false WHERE tenant_id='local' AND project_id='{project}';"
        )
        evidence["cleanup"] = "test_document_deleted_test_project_disabled"
        target = ROOT / "deploy/m1/runtime/knowledge-upload-3mib-verification.json"
        target.write_text(json.dumps(evidence, indent=2) + "\n")
    print("PASS knowledge_upload_3mib", flush=True)


if __name__ == "__main__":
    main()
