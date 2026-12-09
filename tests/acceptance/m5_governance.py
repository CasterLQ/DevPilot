"""Real MySQL/Java/HTTP governance matrix in an isolated fixture tenant; no model calls."""

import argparse
import concurrent.futures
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
    parser.add_argument("--focus", choices=("late-expiry", "automatic"))
    args = parser.parse_args()
    assert args.project.startswith("devpilot-m1-")
    private = ROOT / "deploy/m1/runtime"
    tag = uuid.uuid4().hex[:10]
    tenant = "m5-" + tag
    ids = ["m5-control-a", "m5-control-b"]
    tokens = {
        name: uuid.uuid4().hex + uuid.uuid4().hex
        for name in ("requester", "reviewer", "reader", "analyst")
    }
    checks, actions = {}, []

    def run(cmd):
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=90)
        assert p.returncode == 0, p.stderr[-1000:]
        return p.stdout.strip()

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

    def lit(value):
        return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"

    def wire(path, body=None, *, role="requester", port=38090, expected=200, key=None, method=None):
        headers = {"Authorization": "Bearer " + tokens[role], "Content-Type": "application/json"}
        if key:
            headers["Idempotency-Key"] = key
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}" + path,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                code, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            code, raw = error.code, error.read()
        value = json.loads(raw) if raw else {}
        assert code == expected, (path, code, value)
        return value

    def api(path, body=None, **kw):
        return wire("/api/v1/governance" + path, body, **kw)

    def fixture(path, body=None):
        request = urllib.request.Request(
            "http://127.0.0.1:39090" + path,
            data=json.dumps(body).encode() if body else None,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)

    def wait(check, seconds=40):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                value = check()
                if value:
                    return value
            except (OSError, AssertionError):
                pass
            time.sleep(0.2)
        raise AssertionError("Timed out")

    def count(a):
        return next(
            (
                r["posts"]
                for r in fixture("/counts")
                if r["operation"] == a["operation"]["operation_id"]
            ),
            0,
        )

    def mode(a, value):
        fixture("/control", {"operation": a["operation"]["operation_id"], "mode": value})

    def mark(name):
        checks[name] = True
        (private / "m5-verification.json").write_text(
            json.dumps(
                {
                    "tenant": tenant,
                    "checks": checks,
                    "actions": actions,
                    "sample_action": api("/actions/" + actions[0]["action_id"])
                    if actions
                    else None,
                    "fixture_posts": fixture("/counts"),
                },
                indent=2,
            )
        )
        print("PASS", name, flush=True)

    sql(f"INSERT INTO devpilot_control.tenant VALUES ({lit(tenant)},true)")
    for name, token in tokens.items():
        sql(
            f"INSERT INTO devpilot_control.app_user VALUES ({lit(tenant)},{lit(name)},true);"
            f"INSERT INTO devpilot_control.access_credential(credential_id,tenant_id,user_id,token_hash) VALUES ({lit(tenant + '-' + name)},{lit(tenant)},{lit(name)},{lit(hashlib.sha256(token.encode()).hexdigest())})"
        )
    sql(
        f"INSERT INTO devpilot_control.project(tenant_id,project_id,repository_ref) VALUES ({lit(tenant)},'same-project','suite/test')"
    )
    for name, role in (
        ("requester", "ADMIN"),
        ("reviewer", "ADMIN"),
        ("reader", "READER"),
        ("analyst", "ANALYST"),
    ):
        sql(
            f"INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ({lit(tenant)},'same-project',{lit(name)},{lit(role)})"
        )

    def source(*, bad=None, project_id="same-project", repository="suite/test"):
        suffix = uuid.uuid4().hex
        task, execution, session = (p + suffix for p in ("task-", "execution-", "session-"))
        report = {
            "source_mode": "controlled_governance_fixture",
            "repository": repository,
            "repository_mode": "github",
            "execution_id": execution,
            "outcome": "completed",
            "issues": [
                {
                    "title": "M5治理示例",
                    "recommendation": "仅验证审批写入机制，不代表发现真实缺陷。",
                    "evidence": ["fixture:document:1"],
                }
            ],
            "evidence_catalog": {"fixture:document:1": {"content_hash": "a" * 64}},
        }
        if bad == "reference":
            report["issues"][0]["evidence"] = ["untrusted"]
        if bad == "repo":
            report["repository"] = "elsewhere/repo"
        if bad == "execution":
            report["execution_id"] = "foreign-execution"
        raw = json.dumps(report, ensure_ascii=False).encode()
        ref = {
            "artifact_id": "artifact-" + suffix,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size_bytes": len(raw),
        }
        version = int(
            sql(
                f"SELECT config_version FROM devpilot_control.project WHERE tenant_id={lit(tenant)} AND project_id={lit(project_id)}"
            )
        )
        command = json.dumps(
            {"payload": {"project_config_version": version, "repository_ref": repository}}
        )
        sql(
            f"INSERT INTO devpilot_control.analysis_session(tenant_id,session_id,project_id,user_id) VALUES ({lit(tenant)},{lit(session)},{lit(project_id)},'requester');"
            "INSERT INTO devpilot_control.analysis_task(task_id,tenant_id,project_id,requester_id,session_id,idempotency_key,payload_hash,goal,lifecycle,outcome,task_completed,execution_id,receipt_json) VALUES "
            f"({lit(task)},{lit(tenant)},{lit(project_id)},'requester',{lit(session)},{lit(suffix)},REPEAT('a',64),'controlled governance fixture','SUCCEEDED','completed',true,{lit(execution)},'{{}}');"
            f"INSERT INTO devpilot_control.task_attempt(execution_id,tenant_id,project_id,task_id,attempt_no,generation) VALUES ({lit(execution)},{lit(tenant)},{lit(project_id)},{lit(task)},1,1);"
            f"INSERT INTO devpilot_control.analysis_report VALUES ({lit(execution)},{lit(json.dumps(ref))},UNHEX('{raw.hex()}'));"
            "INSERT INTO devpilot_control.outbox_event(message_id,tenant_id,task_id,exchange_name,routing_key,payload,status) VALUES "
            f"({lit('message-' + suffix)},{lit(tenant)},{lit(task)},'fixture','analysis.requested.v1',{lit(command)},'SENT')"
        )
        return task

    def propose(task=None, key=None, port=38090):
        a = api(
            "/actions",
            {"source_task_id": task or source()},
            key=key or uuid.uuid4().hex,
            expected=202,
            port=port,
        )
        actions.append(
            {
                "action_id": a["action_id"],
                "operation_id": a["operation"]["operation_id"],
                "source_task_id": a["source_task_id"],
            }
        )
        return a

    def approve(a, decision="APPROVED", **kw):
        return api(
            "/approvals/" + a["approval"]["approval_id"] + "/decision",
            {
                "expected_version": a["approval"]["version"],
                "expected_hash": a["content_hash"],
                "decision": decision,
            },
            role="reviewer",
            **kw,
        )

    def resume(a, **kw):
        return api("/actions/" + a["action_id"] + "/resume", {}, **kw)

    def reconcile(a, **kw):
        return api("/actions/" + a["action_id"] + "/reconcile", {}, **kw)

    def get(a):
        return api("/actions/" + a["action_id"])

    def late_expiry():
        a = propose()
        approve(a)
        sql(
            f"UPDATE devpilot_control.governed_action SET expires_at=TIMESTAMPADD(SECOND,2,CURRENT_TIMESTAMP(6)) WHERE action_id={lit(a['action_id'])}"
        )
        ready = "m5-ready-" + uuid.uuid4().hex
        query = (
            "START TRANSACTION; SELECT credential_id FROM devpilot_control.access_credential "
            f"WHERE credential_id={lit(tenant + '-reviewer')} FOR UPDATE;"
            f"SELECT GET_LOCK({lit(ready)},0); SELECT SLEEP(4); COMMIT; SELECT RELEASE_LOCK({lit(ready)})"
        )
        blocker = subprocess.Popen(
            [
                "docker",
                "exec",
                args.project + "-mysql-1",
                "sh",
                "-c",
                'MYSQL_PWD="$(cat /run/secrets/mysql_root_password)" mysql -uroot -N --raw -e "$1"',
                "sh",
                query,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait(lambda: sql(f"SELECT IS_USED_LOCK({lit(ready)})") != "NULL", seconds=3)
            result = resume(a)
            assert result["state"] == "EXPIRED" and count(a) == 0, result
        finally:
            blocker.wait(timeout=10)
        mark("expiry_after_authorization_lock_wait_prevents_consumption")

    if args.focus == "late-expiry":
        late_expiry()
        return

    def automatic():
        # Remove only pending/approved actions from this test's earlier checks.
        for item in actions:
            if get(item)["state"] in ("PENDING_APPROVAL", "APPROVED"):
                api("/actions/" + item["action_id"] + "/cancel", {})
        sql(
            f"INSERT INTO devpilot_control.project(tenant_id,project_id,repository_ref) VALUES ({lit(tenant)},'blocked-project','suite/blocked')"
        )
        for name in ("requester", "reviewer"):
            sql(
                f"INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ({lit(tenant)},'blocked-project',{lit(name)},'ADMIN')"
            )
        blocked = []
        for _ in range(5):
            b = propose(source(project_id="blocked-project", repository="suite/blocked"))
            approve(b)
            blocked.append(b)
        a = propose()
        approve(a)
        run(["python3", "deploy/m5/fixture.py", "--project", args.project, "--automatic-b"])
        wait(lambda: wire("/actuator/health/readiness", port=38091).get("status") == "UP")
        wait(lambda: get(a)["state"] == "SUCCEEDED", seconds=12)
        assert count(a) == 1 and all(count(b) == 0 for b in blocked)
        for b in blocked:
            api("/actions/" + b["action_id"] + "/cancel", {})
        mark("automatic_dispatch_skips_five_unallowed_repositories")

    if args.focus == "automatic":
        automatic()
        return

    # Durable proposal survives API restart and repeats the exact payload/hash.
    a = propose()
    run(["docker", "restart", ids[0]])
    wait(lambda: wire("/actuator/health/readiness").get("status") == "UP")
    replay = api(
        "/actions",
        {"source_task_id": a["source_task_id"]},
        key=sql(
            f"SELECT request_key FROM devpilot_control.governed_action WHERE action_id={lit(a['action_id'])}"
        ),
        expected=202,
    )
    assert replay["payload"] == a["payload"] and replay["action_id"] == a["action_id"]
    approve(a)
    assert resume(a)["state"] == "SUCCEEDED" and count(a) == 1
    mark("approval_wait")

    a = propose()
    approve(a)
    run(["docker", "kill", ids[0]])
    run(["docker", "start", ids[0]])
    wait(lambda: wire("/actuator/health/readiness").get("status") == "UP")
    assert resume(a, port=38091)["state"] == "SUCCEEDED" and count(a) == 1
    mark("approved_before_dispatch")

    a = propose()
    approve(a)
    mode(a, "lost")
    assert resume(a)["state"] == "UNKNOWN" and count(a) == 1
    assert reconcile(a, port=38091)["state"] == "SUCCEEDED" and count(a) == 1
    mark("post_response_lost")

    a = propose()
    approve(a)
    mode(a, "block_after")
    with concurrent.futures.ThreadPoolExecutor() as pool:
        future = pool.submit(resume, a)
        wait(lambda: count(a) == 1)
        run(["docker", "kill", ids[0]])
        try:
            future.result()
        except (OSError, AssertionError):
            pass
    assert (
        sql(
            f"SELECT state FROM devpilot_control.operation_ledger WHERE action_id={lit(a['action_id'])}"
        )
        == "DISPATCHING"
    )
    mode(a, "normal")
    time.sleep(2.2)
    assert reconcile(a, port=38091)["state"] == "SUCCEEDED" and count(a) == 1
    run(["docker", "start", ids[0]])
    wait(lambda: wire("/actuator/health/readiness").get("status") == "UP")
    mark("after_remote_before_db")

    a = propose()
    approve(a)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        results = list(pool.map(lambda port: resume(a, port=port), (38090, 38091)))
    assert get(a)["state"] == "SUCCEEDED" and count(a) == 1
    assert all(r["operation"]["dispatch_count"] == 1 for r in results)
    mark("two_workers")

    a = propose()
    approve(a)
    mode(a, "hidden")
    assert resume(a)["state"] == "UNKNOWN"
    assert api("/actions/" + a["action_id"] + "/cancel", {})["late_cancel"] is True
    mode(a, "normal")
    assert reconcile(a)["state"] == "SUCCEEDED" and get(a)["late_cancel"]
    assert count(a) == 1
    mark("late_cancel")

    a = propose()
    approve(a)
    mode(a, "hidden")
    assert resume(a)["state"] == "UNKNOWN"
    assert reconcile(a)["state"] == "UNKNOWN" and resume(a)["state"] == "UNKNOWN" and count(a) == 1
    mode(a, "normal")
    assert reconcile(a)["state"] == "SUCCEEDED" and count(a) == 1
    mark("unknown_hidden")

    a = propose()
    assert resume(a)["state"] == "PENDING_APPROVAL" and count(a) == 0
    mark("no_write_pending")
    a = propose()
    approve(a, "REJECTED")
    assert resume(a)["state"] == "REJECTED" and count(a) == 0
    mark("no_write_rejected")
    a = propose()
    api("/actions/" + a["action_id"] + "/cancel", {})
    assert resume(a)["state"] == "CANCELLED" and count(a) == 0
    mark("no_write_cancelled")
    a = propose()
    b = approve(a)
    api(
        "/approvals/" + a["approval"]["approval_id"] + "/revoke",
        {"expected_version": b["approval"]["version"], "expected_hash": a["content_hash"]},
    )
    assert resume(a)["state"] == "REVOKED" and count(a) == 0
    mark("no_write_revoked")
    a = propose()
    approve(a)
    # Only this fixture action expiry is changed, before dispatch; operation/permit facts are untouched.
    sql(
        f"UPDATE devpilot_control.governed_action SET expires_at=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE action_id={lit(a['action_id'])}"
    )
    assert resume(a)["state"] == "EXPIRED" and count(a) == 0
    mark("no_write_expired")
    a = propose()
    approve(a)
    sql(
        f"UPDATE devpilot_control.project_membership SET role='READER',auth_version=auth_version+1 WHERE tenant_id={lit(tenant)} AND user_id='reviewer'"
    )
    assert resume(a)["state"] == "FAILED" and count(a) == 0
    sql(
        f"UPDATE devpilot_control.project_membership SET role='ADMIN',auth_version=auth_version+1 WHERE tenant_id={lit(tenant)} AND user_id='reviewer'"
    )
    mark("no_write_role_revoked")

    # Source binding, preview/version, authorization and repository failures.
    for reason in ("reference", "repo", "execution"):
        api("/actions", {"source_task_id": source(bad=reason)}, key=uuid.uuid4().hex, expected=409)
    a = propose()
    d = {"expected_version": 1, "expected_hash": a["content_hash"], "decision": "APPROVED"}
    api("/approvals/" + a["approval"]["approval_id"] + "/decision", d, expected=403)
    api("/approvals/" + a["approval"]["approval_id"] + "/decision", d, role="analyst", expected=404)
    api(
        "/approvals/" + a["approval"]["approval_id"] + "/decision",
        {**d, "expected_hash": "0" * 64},
        role="reviewer",
        expected=409,
    )
    api(
        "/approvals/" + a["approval"]["approval_id"] + "/decision",
        {**d, "expected_version": 9},
        role="reviewer",
        expected=409,
    )
    approve(a)
    approve(a)  # same version+actor+decision is an idempotent replay before consumption
    sql(
        f"UPDATE devpilot_control.project SET config_version=config_version+1 WHERE tenant_id={lit(tenant)}"
    )
    assert resume(a)["state"] == "FAILED" and count(a) == 0
    api(
        "/actions",
        {"source_task_id": a["source_task_id"], "title": "injected"},
        key=uuid.uuid4().hex,
        expected=422,
    )
    mark("source_preview_version_authority_and_config_guards")

    a = propose()
    approve(a)
    resume(a, port=38080, expected=503)
    assert get(a)["operation"]["dispatch_count"] == 0 and count(a) == 0
    mark("default_writer_disabled_preserves_unconsumed_approval")

    a = propose()
    approve(a)
    sql(
        f"UPDATE devpilot_control.governed_action SET payload=JSON_SET(payload,'$.title','tampered') WHERE action_id={lit(a['action_id'])}"
    )
    assert resume(a)["state"] == "FAILED" and count(a) == 0
    a = propose()
    approve(a)
    sql(
        f"UPDATE devpilot_control.analysis_report SET body=CONCAT(body,' ') WHERE execution_id={lit(a['source_execution_id'])}"
    )
    assert resume(a)["state"] == "FAILED" and count(a) == 0
    a = propose()
    approve(a)
    sql(
        f"UPDATE devpilot_control.approval_record SET approved_hash=REPEAT('0',64) WHERE action_id={lit(a['action_id'])}"
    )
    assert resume(a)["state"] == "FAILED" and count(a) == 0
    mark("tampered_payload_report_and_approved_hash_zero_posts")
    late_expiry()

    # A different tenant has the same user/project names and still cannot see this action.
    foreign = tenant + "-other"
    sql(
        f"INSERT INTO devpilot_control.tenant VALUES ({lit(foreign)},true);"
        f"INSERT INTO devpilot_control.app_user VALUES ({lit(foreign)},'requester',true);"
        f"INSERT INTO devpilot_control.project(tenant_id,project_id) VALUES ({lit(foreign)},'same-project');"
        f"INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ({lit(foreign)},'same-project','requester','ADMIN')"
    )
    own = tokens["requester"]
    tokens["requester"] = uuid.uuid4().hex + uuid.uuid4().hex
    sql(
        f"INSERT INTO devpilot_control.access_credential(credential_id,tenant_id,user_id,token_hash) VALUES ({lit(foreign)},{lit(foreign)},'requester',{lit(hashlib.sha256(tokens['requester'].encode()).hexdigest())})"
    )
    api("/actions/" + a["action_id"], expected=404)
    assert api("/actions?project_id=same-project")["total"] == 0
    tokens["requester"] = own
    api("/actions/" + a["action_id"], role="analyst", expected=404)
    api("/actions/" + a["action_id"], role="reader", expected=403)
    assert api("/actions/" + a["action_id"] + "/audit")["total"] > 0
    mark("tenant_owner_minimal_preview_and_audit_scope")

    for item in actions:
        a = {"action_id": item["action_id"], "operation": {"operation_id": item["operation_id"]}}
        assert count(a) <= 1
        resume(a, port=38091)
        assert count(a) <= 1
    assert (
        sum(count({"operation": {"operation_id": item["operation_id"]}}) for item in actions[:13])
        == 7
    )
    mark("all_operations_at_most_one_post_and_terminal_replays")
    automatic()
    print(json.dumps({"checks": checks, "tenant": tenant}), flush=True)


if __name__ == "__main__":
    main()
