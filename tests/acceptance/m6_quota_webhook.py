"""Focused M6 gates against real Java/MySQL/Redis/RabbitMQ and engine services."""

import argparse
import concurrent.futures
import hashlib
import hmac
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    args = p.parse_args()
    assert args.project.startswith("devpilot-m1-")
    private = ROOT / "deploy/m1/runtime"
    secret = json.loads((private / "credentials.json").read_text())
    tag = uuid.uuid4().hex[:10]
    tenant = "m6-" + tag
    token, reader = uuid.uuid4().hex * 2, uuid.uuid4().hex * 2
    hook_secret = "m6-local-fixture-secret"
    names = ("m6-webhook", "m6-redis-unavailable")
    checks, executions = {}, []
    extra = {}
    compose = ["docker", "compose", "-p", args.project, "-f", "deploy/docker-compose.yml"]

    def run(cmd, *, stdin=None, expected=0):
        result = subprocess.run(
            cmd, cwd=ROOT, input=stdin, text=True, capture_output=True, timeout=90
        )
        assert result.returncode == expected, (
            result.returncode,
            result.stderr[-1000:],
            result.stdout[-1000:],
        )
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

    def lit(v):
        return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"

    def http(path, body=None, *, bearer=None, port=38080, expected=200, headers=None, raw=None):
        wire = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        heads = {"Content-Type": "application/json", **(headers or {})}
        if bearer:
            heads["Authorization"] = "Bearer " + bearer
        req = urllib.request.Request(f"http://127.0.0.1:{port}" + path, data=wire, headers=heads)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                status, payload = r.status, r.read()
        except urllib.error.HTTPError as error:
            status, payload = error.code, error.read()
        value = json.loads(payload) if payload else {}
        if expected is None:
            return status, value
        assert status == expected, (path, status, value)
        return value

    def api(path, body=None, **kw):
        return http("/api/v1" + path, body, bearer=kw.pop("bearer", token), **kw)

    def internal(op, body, **kw):
        return http("/internal/v1/quota/" + op, body, bearer=secret["engine_control_token"], **kw)

    def wait(check, seconds=50):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                value = check()
                if value:
                    return value
            except (OSError, AssertionError):
                pass
            time.sleep(0.3)
        raise AssertionError("Timed out")

    def mark(name):
        checks[name] = True
        (private / "m6-verification.json").write_text(
            json.dumps(
                {"checks": checks, "tenant": tenant, "executions": executions, **extra}, indent=2
            )
        )
        print("PASS", name, flush=True)

    def engine(data, expected=0):
        return json.loads(
            run(
                [
                    "docker",
                    "exec",
                    "-i",
                    args.project + "-agent-engine-1",
                    "python",
                    "/tmp/m6_engine.py",
                ],
                stdin=json.dumps(data),
                expected=expected,
            )
        )

    def task(project="p1", lease=True):
        receipt = api(
            "/tasks",
            {"project_id": project, "message": "M6 controlled read-only quota fixture"},
            headers={"Idempotency-Key": uuid.uuid4().hex},
            expected=202,
        )
        command = json.loads(
            sql(
                f"SELECT CONVERT(payload USING utf8mb4) FROM devpilot_control.outbox_event WHERE task_id={lit(receipt['task_id'])} AND routing_key='analysis.requested.v1'"
            )
        )
        executions.append(receipt["execution_id"])
        occupied = engine({"op": "lease", "command": command}) if lease else None
        return command, occupied

    def reserve(command, lease, **kw):
        body = {
            "schema_version": "1.0",
            "call_id": "call-" + str(uuid.uuid4()),
            "command": command,
            **lease,
            "role": "M6Fixture",
            "provider": "fixture",
        }
        result = internal("reserve", body, **kw)
        return body, result

    def settle(body, input_tokens=None, output_tokens=None, **kw):
        payload = {
            "schema_version": "1.0",
            "call_id": body["call_id"],
            "execution_id": body["command"]["execution_id"],
            "generation": body["command"]["generation"],
            "lease_epoch": body["lease_epoch"],
            "worker_id": body["worker_id"],
            "usage_status": "reported" if input_tokens is not None else "unavailable",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
        return internal("settle", payload, **kw), payload

    def hook(body, delivery=None, event="issues", **kw):
        raw = json.dumps(body, ensure_ascii=False).encode()
        headers = {
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": delivery or uuid.uuid4().hex,
            "X-Hub-Signature-256": "sha256="
            + hmac.new(hook_secret.encode(), raw, hashlib.sha256).hexdigest(),
        }
        return http(
            "/api/v1/integrations/github/webhook",
            port=38092,
            raw=raw,
            headers=headers,
            expected=kw.pop("expected", 202),
            **kw,
        )

    try:
        run(compose + ["stop", "-t", "1", "agent-worker"])
        run(
            [
                "docker",
                "cp",
                "tests/acceptance/m6_engine.py",
                args.project + "-agent-engine-1:/tmp/m6_engine.py",
            ]
        )
        for name, port in zip(names, (38092, 38093), strict=True):
            exists = subprocess.run(
                ["docker", "inspect", "-f", '{{index .Config.Labels "devpilot.m6-fixture"}}', name],
                capture_output=True,
                text=True,
            )
            if exists.returncode == 0:
                assert exists.stdout.strip() == "true"
                run(["docker", "rm", "-f", name])
            cmd = [
                "docker",
                "run",
                "-d",
                "--name",
                name,
                "--label",
                "devpilot.m6-fixture=true",
                "--network",
                args.project + "_default",
                "--memory",
                "640m",
                "-p",
                f"127.0.0.1:{port}:8080",
                "--env-file",
                str(private / "control.env"),
                "-e",
                "DEVPILOT_GITHUB_WEBHOOK_ENABLED=true",
                "-e",
                "DEVPILOT_GITHUB_WEBHOOK_SECRET=" + hook_secret,
            ]
            if name == names[1]:
                cmd += ["-e", "DEVPILOT_REDIS_HOST=127.0.0.1", "-e", "DEVPILOT_REDIS_PORT=1"]
            run(cmd + ["devpilot-control-plane:m6"])
        wait(lambda: http("/actuator/health/readiness", port=38092).get("status") == "UP")
        wait(lambda: http("/actuator/health/liveness", port=38093).get("status") == "UP")
        sql(f"INSERT INTO devpilot_control.tenant VALUES ({lit(tenant)},true)")
        for user, value, role in (("same-user", token, "ADMIN"), ("reader", reader, "READER")):
            sql(
                f"INSERT INTO devpilot_control.app_user VALUES ({lit(tenant)},{lit(user)},true);"
                f"INSERT INTO devpilot_control.access_credential(credential_id,tenant_id,user_id,token_hash) VALUES ({lit(tenant + '-' + user)},{lit(tenant)},{lit(user)},{lit(hashlib.sha256(value.encode()).hexdigest())})"
            )
        for project in ("p1", "p2", "hook"):
            sql(
                f"INSERT INTO devpilot_control.project(tenant_id,project_id,repository_ref,config_version,knowledge_version) SELECT {lit(tenant)},{lit(project)},'suite/test',config_version,knowledge_version FROM devpilot_control.project WHERE tenant_id='local' AND project_id='devpilot';"
                f"INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ({lit(tenant)},{lit(project)},'same-user','ADMIN'),({lit(tenant)},{lit(project)},'reader','READER')"
            )
        installation, repository = int(tag[:8], 16) + 1, int(tag[2:10], 16) + 1
        sql(
            f"INSERT INTO devpilot_control.github_webhook_binding VALUES ({installation},{repository},'suite/test',{lit(tenant)},'hook','same-user',{lit(tenant + '-same-user')},true)"
        )
        payload = {
            "action": "opened",
            "installation": {"id": installation},
            "repository": {"id": repository, "full_name": "suite/test"},
            "issue": {"number": 7, "body": "untrusted content", "user": {"type": "User"}},
            "sender": {"type": "User"},
            "tenant_id": "forged",
            "project_id": "p1",
        }
        path = "/api/v1/integrations/github/webhook"
        http(
            path,
            raw=b"{}",
            port=38092,
            headers={"X-GitHub-Delivery": "unsigned", "X-GitHub-Event": "issues"},
            expected=401,
        )
        signed = json.dumps(payload).encode()
        http(
            path,
            raw=signed + b" ",
            port=38092,
            headers={
                "X-GitHub-Delivery": "changed",
                "X-GitHub-Event": "issues",
                "X-Hub-Signature-256": "sha256="
                + hmac.new(hook_secret.encode(), signed, hashlib.sha256).hexdigest(),
            },
            expected=401,
        )
        http(path, raw=b"x" * 262145, port=38092, expected=413)
        http(path, raw=b"{}", port=38080, expected=503)
        mark("raw_signature_body_limit_and_default_webhook_disabled")

        delivery = uuid.uuid4().hex
        with concurrent.futures.ThreadPoolExecutor() as pool:
            receipts = list(pool.map(lambda _: hook(payload, delivery), range(2)))
        assert receipts[0] == receipts[1] and receipts[0]["status"] == "ACCEPTED"
        created = receipts[0]["task_id"]
        assert (
            sql(
                f"SELECT CONCAT(tenant_id,'/',project_id) FROM devpilot_control.analysis_task WHERE task_id={lit(created)}"
            )
            == tenant + "/hook"
        )
        assert (
            sql(f"SELECT COUNT(*) FROM devpilot_control.outbox_event WHERE task_id={lit(created)}")
            == "1"
        )
        hook({**payload, "extra": "changed"}, delivery, expected=409)
        mark("concurrent_delivery_idempotency_atomic_task_outbox_and_trusted_mapping")
        assert hook({**payload, "action": "closed"})["status"] == "IGNORED"
        assert hook(payload, event="push")["status"] == "IGNORED"
        assert (
            hook({**payload, "repository": {"id": repository + 1, "full_name": "suite/test"}})[
                "status"
            ]
            == "IGNORED"
        )
        assert hook({**payload, "sender": {"type": "Bot"}})["status"] == "IGNORED"
        assert (
            hook(
                {**payload, "issue": {"number": 7, "body": "<!-- devpilot-operation:fixture -->"}}
            )["status"]
            == "IGNORED"
        )
        mark("event_action_repository_bot_and_operation_loop_guards")
        failed_delivery = uuid.uuid4().hex
        sql(
            f"UPDATE devpilot_control.access_credential SET enabled=false WHERE credential_id={lit(tenant + '-same-user')}"
        )
        hook(payload, failed_delivery, expected=401)
        assert (
            sql(
                f"SELECT COUNT(*) FROM devpilot_control.github_webhook_delivery WHERE delivery_id={lit(failed_delivery)}"
            )
            == "0"
        )
        sql(
            f"UPDATE devpilot_control.access_credential SET enabled=true WHERE credential_id={lit(tenant + '-same-user')}"
        )
        assert hook(payload, failed_delivery)["status"] == "ACCEPTED"
        mark("revoked_mapping_actor_rolls_back_delivery_and_admission")

        command, lease = task()
        amount = command["payload"]["context_budget"] + command["payload"]["output_budget"]
        sql(
            f"INSERT INTO devpilot_control.quota_policy VALUES ({lit(tenant)},'TENANT','',{amount * 3}),({lit(tenant)},'PROJECT','p1',{amount}),({lit(tenant)},'PROJECT','p2',{amount * 5})"
        )
        contenders = [
            {
                "schema_version": "1.0",
                "call_id": "call-" + str(uuid.uuid4()),
                "command": command,
                **lease,
                "role": "M6Fixture",
                "provider": "fixture",
            }
            for _ in range(2)
        ]
        with concurrent.futures.ThreadPoolExecutor() as pool:
            admissions = list(
                pool.map(lambda body: internal("reserve", body, expected=None), contenders)
            )
        assert sorted(result[0] for result in admissions) == [200, 429], admissions
        winner = next(i for i, result in enumerate(admissions) if result[0] == 200)
        a, reserved = contenders[winner], admissions[winner][1]
        extra["reservation_sample"] = reserved
        assert internal("reserve", a) == reserved
        internal("reserve", {**a, "role": "changed"}, expected=409)
        reserve(command, lease, expected=429)
        command2, lease2 = task("p2")
        b, _ = reserve(command2, lease2)
        c, _ = reserve(command2, lease2)
        reserve(command2, lease2, expected=429)
        assert api("/quota?project_id=p1")["buckets"][0]["charged_or_held_tokens"] == amount * 3
        mark("tenant_project_limits_and_stable_call_reservation_replay")
        assert settle(b)[0]["state"] == "UNKNOWN"
        assert settle(b)[0]["actual_tokens"] is None
        assert settle(a, 9, 3)[0]["actual_tokens"] == 12
        assert settle(a, 9, 3)[0]["actual_tokens"] == 12
        settle(a, 9, 4, expected=409)
        assert settle(c, amount * 4, 0)[0]["actual_tokens"] == amount * 4
        reserve(command2, lease2, expected=429)
        mark("unknown_holds_known_settlement_idempotency_and_actual_overrun")
        sql(
            f"UPDATE devpilot_control.quota_policy SET token_limit=10000000 WHERE tenant_id={lit(tenant)}"
        )
        bad = {**a, "call_id": "call-" + str(uuid.uuid4())}
        internal("reserve", bad, port=38093, expected=503)
        assert (
            sql(
                f"SELECT COUNT(*) FROM devpilot_control.quota_reservation WHERE call_id={lit(bad['call_id'])}"
            )
            == "0"
        )
        assert settle(b, 5, 2, port=38093)[0]["actual_tokens"] == 7
        mark("redis_unavailable_blocks_new_reservations_but_not_durable_settlement")
        day = api("/quota?project_id=p1")["quota_day"]
        keys = [
            "devpilot:m6:quota:"
            + hashlib.sha256((tenant + "\n" + kind + "\n" + project).encode()).hexdigest()
            + ":"
            + day
            for kind, project in (("TENANT", ""), ("PROJECT", "p1"))
        ]
        engine({"op": "cache_loss", "keys": keys})
        d, _ = reserve(command, lease)
        expected_used = amount * 5 + 19
        assert api("/quota?project_id=p1")["buckets"][0]["charged_or_held_tokens"] == expected_used
        mark("lost_redis_counters_rebuild_from_mysql_authority")
        stale = {
            **d,
            "call_id": "call-" + str(uuid.uuid4()),
            "lease_epoch": lease["lease_epoch"] + 1,
        }
        internal("reserve", stale, expected=403)
        _, measured = settle(a, 9, 3)
        internal("settle", {**measured, "lease_epoch": measured["lease_epoch"] + 1}, expected=409)
        sql(
            f"UPDATE devpilot_engine.execution_job SET lease_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE execution_id={lit(command['execution_id'])}"
        )
        internal("reserve", {**d, "call_id": "call-" + str(uuid.uuid4())}, expected=403)
        mark("stale_epoch_expired_lease_and_settlement_scope_fencing")

        command3, _ = task("p2")
        recorded = engine({"op": "record", "command": command3})
        assert recorded["usage_persisted_during_outage_then_settled"]
        assert (
            sql(
                f"SELECT actual_tokens FROM devpilot_control.quota_reservation WHERE call_id={lit(recorded['call_id'])}"
            )
            == "12"
        )
        mark("engine_usage_outbox_survives_control_unavailable_then_replays")
        command4, _ = task("p2")
        crashed = engine({"op": "record", "command": command4, "crash": True}, expected=71)
        sql(
            f"UPDATE devpilot_engine.execution_job SET lease_until=TIMESTAMPADD(SECOND,-1,CURRENT_TIMESTAMP(6)) WHERE execution_id={lit(command4['execution_id'])}"
        )
        engine({"op": "flush", "call_id": crashed["call_id"]})
        assert (
            sql(
                f"SELECT state FROM devpilot_control.quota_reservation WHERE call_id={lit(crashed['call_id'])}"
            )
            == "UNKNOWN"
        )
        mark("process_exit_after_reservation_keeps_unknown_hold")

        diag = api("/ops/diagnostics?project_id=p2")
        assert diag["dlq"]["project_message_count"] is None and "executions" in diag["engine"]
        api("/ops/diagnostics?project_id=p2", bearer=reader, expected=403)
        queues = json.loads(run(["python3", "deploy/m6/diagnose.py", "--project", args.project]))
        assert any(q["name"] == "devpilot.dlq.v1" for q in queues["queues"])
        mark("admin_scoped_diagnostics_and_host_dlq_totals")

        # Resume the normal execution role, then prove one real Agno task uses the new quota path.
        live_project = "m6-native-" + tag
        local = http("/api/v1/me", bearer=secret["access_token"])
        sql(
            f"INSERT INTO devpilot_control.project(tenant_id,project_id,config_version,knowledge_version) SELECT 'local',{lit(live_project)},config_version,knowledge_version FROM devpilot_control.project WHERE tenant_id='local' AND project_id='devpilot';"
            f"INSERT INTO devpilot_control.project_membership(tenant_id,project_id,user_id,role) VALUES ('local',{lit(live_project)},{lit(local['user_id'])},'ADMIN')"
        )
        clone = """import json,shutil,sys
from pathlib import Path
from devpilot_engine.analysis.scope import digest
from devpilot_engine.storage.database import database
t,p,repo=sys.argv[1:]
with database() as c,c.cursor() as q:
 q.execute("SELECT * FROM m3_runtime WHERE tenant_id='local' AND project_id='devpilot' ORDER BY config_version DESC LIMIT 1");base=q.fetchone();r=json.loads(base['settings_json']);root=Path('/var/lib/devpilot')/digest([t,p]);root.mkdir()
 if repo:r['repository_ref']=repo
 for f in ['workspace','docs','vectors']:
  target=root/f;shutil.copytree(r[f],target);r[f]=str(target)
 catalog=Path(r['vectors'])/'project-documents.json';entries=json.loads(catalog.read_text())
 for e in entries:e['project_id']=digest([t,p]);q.execute('INSERT INTO m3_document VALUES (%s,%s,%s,%s,true)',(t,p,e['source'],e['content_hash']))
 catalog.write_text(json.dumps(entries));q.execute('INSERT INTO m3_runtime VALUES (%s,%s,%s,%s,%s,true)',(t,p,base['config_version'],base['knowledge_version'],json.dumps(r)));c.commit()
"""
        run(
            [
                "docker",
                "exec",
                "-i",
                args.project + "-resource-worker-1",
                "python",
                "-c",
                clone,
                "local",
                live_project,
                "",
            ]
        )
        run(
            [
                "docker",
                "exec",
                "-i",
                args.project + "-resource-worker-1",
                "python",
                "-c",
                clone,
                tenant,
                "hook",
                "suite/test",
            ]
        )
        run(compose + ["start", "agent-worker"])
        native = http(
            "/api/v1/tasks",
            {"project_id": live_project, "message": "根据项目文档概述架构"},
            bearer=secret["access_token"],
            headers={"Idempotency-Key": uuid.uuid4().hex},
            expected=202,
        )
        result = wait(
            lambda: (
                v
                if (v := http("/api/v1/tasks/" + native["task_id"], bearer=secret["access_token"]))[
                    "lifecycle"
                ]
                in ("SUCCEEDED", "FAILED", "CANCELLED")
                else None
            ),
            seconds=100,
        )
        assert result["lifecycle"] == "SUCCEEDED", result
        calls = int(
            sql(
                f"SELECT COUNT(*) FROM devpilot_engine.m6_quota_call WHERE execution_id={lit(native['execution_id'])}"
            )
        )
        assert (
            calls > 0
            and int(
                sql(
                    f"SELECT COUNT(*) FROM devpilot_control.quota_reservation WHERE execution_id={lit(native['execution_id'])}"
                )
            )
            == calls
        )
        assert (
            sql(
                f"SELECT COUNT(*) FROM devpilot_engine.m6_quota_call WHERE execution_id={lit(native['execution_id'])} AND settlement_state<>'DONE'"
            )
            == "0"
        )
        hooked = wait(
            lambda: (
                v
                if (v := api("/tasks/" + created))["lifecycle"]
                in ("SUCCEEDED", "FAILED", "CANCELLED")
                else None
            ),
            seconds=100,
        )
        assert hooked["lifecycle"] == "SUCCEEDED", hooked
        hook_calls = int(
            sql(
                f"SELECT COUNT(*) FROM devpilot_control.quota_reservation WHERE execution_id=(SELECT execution_id FROM devpilot_control.analysis_task WHERE task_id={lit(created)})"
            )
        )
        assert hook_calls > 0
        extra.update(
            native_task=native["task_id"],
            native_calls=calls,
            webhook_task=created,
            webhook_calls=hook_calls,
            diagnostics=diag,
        )
        mark("real_agno_offline_task_and_webhook_task_use_quota_path")
        print(
            json.dumps(
                {
                    "checks": checks,
                    "tenant": tenant,
                    "native_task": native["task_id"],
                    "native_calls": calls,
                }
            ),
            flush=True,
        )
    finally:
        run(compose + ["start", "agent-worker"])
        for name in names:
            found = subprocess.run(
                ["docker", "inspect", "-f", '{{index .Config.Labels "devpilot.m6-fixture"}}', name],
                capture_output=True,
                text=True,
            )
            if found.returncode == 0 and found.stdout.strip() == "true":
                run(["docker", "rm", "-f", name])


if __name__ == "__main__":
    main()
