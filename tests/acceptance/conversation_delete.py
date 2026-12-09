"""Validate conversation deletion via the real BFF and isolated SQL fixtures."""

import argparse
import hashlib
import json
import secrets
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="devpilot-m1-20261116")
    parser.add_argument("--bff-base", default="http://127.0.0.1:33000")
    args = parser.parse_args()
    suffix = uuid.uuid4().hex[:10]
    tenant, foreign_tenant = "conversation-" + suffix, "foreign-" + suffix
    owner_token, stranger_token, foreign_token = [
        secrets.token_hex(32) for _ in range(3)
    ]
    task, session = "task-" + str(uuid.uuid4()), "session-delete-" + suffix
    execution = "execution-" + str(uuid.uuid4())
    project = "delete-test"
    checks = []

    def sql(statement):
        return subprocess.check_output(
            [
                "docker",
                "exec",
                "-i",
                args.project + "-mysql-1",
                "sh",
                "-c",
                "MYSQL_PWD=$(cat /run/secrets/mysql_root_password) exec mysql -uroot -N -B",
            ],
            input=statement,
            text=True,
        ).strip()

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *unused):
            return None

    def request(path, *, method="GET", data=None, cookie="", csrf="", expected=200):
        headers = {
            "Origin": "http://localhost:3000",
            "Content-Type": "application/json",
        }
        if cookie:
            headers["Cookie"] = cookie
        if csrf:
            headers["X-CSRF-TOKEN"] = csrf
        raw = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(args.bff_base + path, raw, headers, method=method)
        try:
            response = urllib.request.build_opener(NoRedirect).open(req, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body, status, response_headers = (
                response.read(),
                response.code,
                response.headers,
            )
        assert status == expected, (path, status, expected, body[:300])
        return (json.loads(body) if body else None), response_headers

    def login(token):
        req = urllib.request.Request(
            args.bff_base + "/api/session",
            urllib.parse.urlencode({"token": token}).encode(),
            {
                "Origin": "http://localhost:3000",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            urllib.request.build_opener(NoRedirect).open(req, timeout=15)
            raise AssertionError("login did not redirect")
        except urllib.error.HTTPError as response:
            assert response.code == 303 and response.headers["Location"].endswith(
                "/dashboard"
            )
            cookie = next(
                c.split(";", 1)[0]
                for c in response.headers.get_all("Set-Cookie")
                if c.startswith("SESSION=")
            )
            response.close()
        body, _ = request("/api/session/csrf", cookie=cookie)
        return {"cookie": cookie, "csrf": body["token"]}

    def mark(name):
        checks.append(name)
        print("PASS " + name, flush=True)

    receipt = dict(
        task_id=task,
        execution_id=execution,
        attempt_no=1,
        generation=1,
        project_id=project,
        session_id=session,
        lifecycle="SUCCEEDED",
        outcome="completed",
        task_completed=True,
    )
    payload = json.dumps(receipt)
    seed = []
    for current_tenant, identities in [
        (tenant, [("owner", owner_token), ("stranger", stranger_token)]),
        (foreign_tenant, [("owner", foreign_token)]),
    ]:
        seed += [
            f"INSERT INTO devpilot_control.tenant VALUES ('{current_tenant}',true);",
            f"INSERT INTO devpilot_control.project(tenant_id,project_id) VALUES ('{current_tenant}','{project}');",
        ]
        for user, token in identities:
            credential = "cred-" + uuid.uuid4().hex
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            seed += [
                f"INSERT INTO devpilot_control.app_user VALUES ('{current_tenant}','{user}',true);",
                f"INSERT INTO devpilot_control.access_credential(credential_id,tenant_id,user_id,token_hash) VALUES ('{credential}','{current_tenant}','{user}','{token_hash}');",
                f"INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ('{current_tenant}','{project}','{user}','ADMIN');",
            ]
    for index in range(22):
        seed.append(
            f"INSERT INTO devpilot_control.analysis_session(tenant_id,session_id,project_id,user_id) VALUES ('{tenant}','page-{suffix}-{index:02d}','{project}','owner');"
        )
    seed += [
        f"INSERT INTO devpilot_control.analysis_session(tenant_id,session_id,project_id,user_id) VALUES ('{tenant}','{session}','{project}','owner');",
        f"INSERT INTO devpilot_control.analysis_task(task_id,tenant_id,project_id,requester_id,session_id,idempotency_key,payload_hash,goal,lifecycle,outcome,task_completed,execution_id,receipt_json) VALUES ('{task}','{tenant}','{project}','owner','{session}','fixture',REPEAT('a',64),'conversation deletion fixture','SUCCEEDED','completed',true,'{execution}','{payload}');",
    ]
    sql("\n".join(seed))
    try:
        owner, stranger, foreign = (
            login(owner_token),
            login(stranger_token),
            login(foreign_token),
        )
        url = "/api/proxy/v1/conversations/" + session + "?project_id=" + project
        listing = "/api/proxy/v1/conversations?project_id=" + project
        before, _ = request(listing, **owner)
        assert before["total"] == 23
        request(url, method="DELETE", data={}, expected=401)
        request(url, method="DELETE", data={}, cookie=owner["cookie"], expected=403)
        request(url, method="DELETE", data={}, **stranger, expected=404)
        request(url, method="DELETE", data={}, **foreign, expected=404)
        request(
            url.replace(project, "unknown-project"),
            method="DELETE",
            data={},
            **owner,
            expected=404,
        )
        mark("bff_session_csrf_owner_project_tenant_boundaries")
        deleted, _ = request(url, method="DELETE", data={}, **owner)
        assert deleted == {
            "deleted": True,
            "session_id": session,
            "project_id": project,
        }
        replay, _ = request(url, method="DELETE", data={}, **owner)
        assert replay == deleted
        mark("idempotent_server_side_deletion")
        after, _ = request(listing, **owner)
        next_page, _ = request(listing + "&offset=20", **owner)
        assert (
            after["total"] == 22
            and len(after["items"]) == 20
            and len(next_page["items"]) == 2
        )
        assert session not in [
            row["session_id"] for row in after["items"] + next_page["items"]
        ]
        request(
            "/api/proxy/v1/tasks?project_id=" + project + "&session_id=" + session,
            **owner,
            expected=404,
        )
        mark("fresh_history_and_pagination_hide_deleted_conversation")
        # Read the original task through its normal task-center endpoint.
        retained, _ = request("/api/proxy/v1/tasks/" + task, **owner)
        assert retained["task_id"] == task
        task_page, _ = request("/api/proxy/v1/tasks?project_id=" + project, **owner)
        assert task_page["total"] == 1
        mark("task_center_and_task_receipt_retained")
        # Direct Java request includes the normal idempotency key. It must reject
        # the deleted session before creating another task or outbox entry.
        req = urllib.request.Request(
            "http://127.0.0.1:38080/api/v1/tasks",
            json.dumps(
                {
                    "project_id": project,
                    "session_id": session,
                    "message": "should be rejected",
                }
            ).encode(),
            {
                "Authorization": "Bearer " + owner_token,
                "Idempotency-Key": "deleted-session-continuation",
                "Content-Type": "application/json",
            },
        )
        try:
            urllib.request.urlopen(req, timeout=10)
            raise AssertionError("deleted session accepted continuation")
        except urllib.error.HTTPError as error:
            assert error.code == 404
            error.close()
        assert (
            sql(
                f"SELECT COUNT(*) FROM devpilot_control.analysis_task WHERE tenant_id='{tenant}'"
            )
            == "1"
        )
        mark("continuation_rejected_without_creating_a_task")
        sql(
            f"UPDATE devpilot_control.project_membership SET role='READER' WHERE tenant_id='{tenant}' AND user_id='owner';"
        )
        request(
            "/api/proxy/v1/conversations/page-" + suffix + "-00?project_id=" + project,
            method="DELETE",
            data={},
            **owner,
        )
        mark("reader_can_remove_own_history")
        result = dict(
            tenant_id=tenant,
            session_id=session,
            task_id=task,
            checks=checks,
            fixture="synthetic_sql_conversation_and_task",
            model_calls=0,
            github_writes=0,
        )
        Path("deploy/m1/runtime/conversation-delete-verification.json").write_text(
            json.dumps(result, indent=2) + "\n"
        )
        print("PASS conversation_delete", flush=True)
    finally:
        sql(
            f"UPDATE devpilot_control.access_credential SET enabled=false WHERE tenant_id IN ('{tenant}','{foreign_tenant}'); UPDATE devpilot_control.tenant SET enabled=false WHERE tenant_id IN ('{tenant}','{foreign_tenant}');"
        )


if __name__ == "__main__":
    main()
