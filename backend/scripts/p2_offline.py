"""Real HTTP/MCP/process failure matrix against an independently persisted fixture."""

import json
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from p2_common import configuration
from p2_lifecycle import OwnedProcess

SCRIPTS = Path(__file__).resolve().parent


def stop(process):
    if isinstance(process, OwnedProcess):
        process.close_owner()
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=15
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def command(folder, role, phase="normal", fixture_url="", task="", output=None):
    result = [
        sys.executable,
        str(SCRIPTS / "p2_process.py"),
        "--directory",
        str(folder),
        "--role",
        role,
        "--phase",
        phase,
    ]
    if fixture_url:
        result += ["--fixture-url", fixture_url]
    if task:
        result += ["--task", task]
    if output:
        result += ["--output", str(output)]
    return result


def child(command_args, expected=0, timeout=70, env=None):
    process = OwnedProcess(command_args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    finally:
        stop(process)
    if process.returncode != expected:
        raise RuntimeError(
            "Child exit mismatch: "
            + str(process.returncode)
            + " "
            + (stdout + stderr).decode(errors="replace")[-3500:]
        )
    return process.pid


@contextmanager
def server(folder, role="api", phase="normal", fixture_url="", env=None):
    ready = folder / ("fixture-ready.json" if role == "fixture" else "api-ready.json")
    ready.unlink(missing_ok=True)
    args = (
        [sys.executable, str(SCRIPTS / "p2_fixture.py"), "--directory", str(folder)]
        if role == "fixture"
        else command(folder, role, phase, fixture_url)
    )
    with (folder / (role + "-" + phase + ".log")).open("wb") as log:
        process = OwnedProcess(args, stdout=log, stderr=log, env=env)
        try:
            deadline = time.monotonic() + 45
            while not ready.exists():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Server did not start: " + role)
                time.sleep(0.05)
            data = json.loads(ready.read_text(encoding="utf-8"))
            while True:
                try:
                    response = httpx.get(
                        data["url"] + ("/_stats" if role == "fixture" else "/health"), timeout=1
                    )
                    if response.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Server readiness failed: " + role)
                time.sleep(0.05)
            yield process, data["url"]
        finally:
            stop(process)


def identity(folder, user):
    from devpilot.auth.service import AuthService

    return {
        "Authorization": "Bearer " + AuthService(configuration(folder).db_file).issue_token(user)
    }


def request(client, method, path, expected=200, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == expected, (
        method,
        path,
        response.status_code,
        response.text[:500],
    )
    return response.json()


def propose(client, key, expected=202):
    return request(
        client,
        "POST",
        "/devpilot/actions",
        expected,
        headers={"Idempotency-Key": key},
        json={"source_task_id": "p2-source"},
    )


def approve(client, reviewer, action):
    return request(
        client,
        "POST",
        f"/devpilot/approvals/{action['approval_id']}/decision",
        headers=reviewer,
        json={"decision": "approve", "expected_version": action["version"]},
    )


def stats(fixture_url):
    response = httpx.get(fixture_url + "/_stats", timeout=10)
    response.raise_for_status()
    return response.json()


def assert_views(client, action):
    url = "/devpilot/tasks/" + action["task_id"]
    task = request(client, "GET", url)
    stream = client.get(url + "/events", params={"follow": "false"})
    stream.raise_for_status()
    events = [
        json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")
    ]
    assert [e["event_id"] for e in events] == [e["event_id"] for e in task["events"]]
    preview = request(client, "GET", "/devpilot/actions/" + action["action_id"])
    for field in (
        "status",
        "lifecycle",
        "outcome",
        "native_status",
        "task_completed",
        "operation_state",
        "issue_number",
        "late_cancel",
    ):
        assert task[field] == preview[field] == events[-1]["result"][field], field
    return task


def worker(folder, fixture_url, action, phase="normal", expected=0, label="worker"):
    output = folder / (label + ".json")
    pid = child(command(folder, "worker", phase, fixture_url, action["task_id"], output), expected)
    result = (
        json.loads(output.read_text(encoding="utf-8")) if expected == 0 else {"exit_code": expected}
    )
    return {"pid": pid, **result}


def run_case(folder, name, execution_id):
    folder.mkdir()
    (folder / "config.json").write_text(
        json.dumps(
            {
                "mode": "offline",
                "repository": "test-org/demo",
                "execution_id": execution_id + ":" + name,
            }
        ),
        encoding="utf-8",
    )
    setup_pid = child(command(folder, "setup", output=folder / "setup.json"))
    owner = identity(folder, "requester")
    reviewer = identity(folder, "reviewer")
    pids = [setup_pid]
    with server(folder, "fixture") as (fixture, fixture_url):
        pids.append(fixture.pid)
        if name == "approval_wait":
            with server(folder, phase="approval-wait", fixture_url=fixture_url) as (api, url):
                pids.append(api.pid)
                try:
                    with httpx.Client(base_url=url, headers=owner, timeout=15) as client:
                        propose(client, name)
                    raise AssertionError("Expected process exit before proposal response")
                except httpx.HTTPError:
                    pass
                assert api.wait(timeout=15) == 40
                assert stats(fixture_url)["issues"] == []
        with server(folder, fixture_url=fixture_url) as (api, url):
            pids.append(api.pid)
            with httpx.Client(base_url=url, headers=owner, timeout=50) as client:
                action = propose(client, name)
                same = propose(client, name)
                assert same["action_id"] == action["action_id"]
                assert not action["task_completed"] and action["native_status"] == "PAUSED"
                task_url = "/devpilot/tasks/" + action["task_id"]
                initial = assert_views(client, action)
                assert stats(fixture_url)["post_counts"] == {}
                if name.startswith("no_write_"):
                    variant = name.removeprefix("no_write_")
                    if variant == "pending":
                        request(client, "POST", task_url + "/resume", 409)
                    elif variant == "rejected":
                        request(
                            client,
                            "POST",
                            f"/devpilot/approvals/{action['approval_id']}/decision",
                            headers=reviewer,
                            json={"decision": "reject", "expected_version": 1},
                        )
                    elif variant == "cancelled":
                        request(client, "POST", task_url + "/cancel")
                    elif variant == "revoked":
                        approve(client, reviewer, action)
                        request(
                            client,
                            "POST",
                            f"/devpilot/approvals/{action['approval_id']}/revoke",
                            json={"expected_version": 2},
                        )
                    elif variant in {"expired", "role_revoked"}:
                        approve(client, reviewer, action)
                        if variant == "role_revoked":
                            from devpilot.auth.service import AuthService

                            AuthService(configuration(folder).db_file).set_roles(
                                "reviewer", "default", []
                            )
                    worker_result = worker(
                        folder,
                        fixture_url,
                        action,
                        "deadline" if variant == "expired" else "normal",
                        label="negative-worker",
                    )
                    pids.append(worker_result["pid"])
                    task = assert_views(client, action)
                    assert not task["task_completed"]
                    assert stats(fixture_url)["post_counts"] == {}
                else:
                    # Privilege and cursor negatives go through real HTTP.
                    request(
                        client,
                        "POST",
                        f"/devpilot/approvals/{action['approval_id']}/decision",
                        403,
                        json={"decision": "approve", "expected_version": 1},
                    )
                    request(
                        client,
                        "GET",
                        task_url + "/events",
                        400,
                        headers={"Last-Event-ID": "forged"},
                    )
                    request(client, "GET", task_url, 404, headers=identity(folder, "outsider"))
                    approve(client, reviewer, action)
                    if name == "approved_before_dispatch":
                        crashed = worker(
                            folder, fixture_url, action, "before-dispatch", 41, "crashed"
                        )
                        pids.append(crashed["pid"])
                        assert stats(fixture_url)["post_counts"] == {}
                    elif name == "after_remote_before_db":
                        crashed = worker(folder, fixture_url, action, "after-remote", 42, "crashed")
                        pids.append(crashed["pid"])
                        pids.append(json.loads((folder / "writer-pid.json").read_text())["pid"])
                        assert stats(fixture_url)["post_counts"] == {action["operation_id"]: 1}
                    elif name in {"post_response_lost", "late_cancel", "unknown_hidden"}:
                        httpx.post(
                            fixture_url + "/_control", json={"drop_response": True}, timeout=10
                        ).raise_for_status()
                        lost = worker(folder, fixture_url, action, label="lost")
                        pids.append(lost["pid"])
                        assert lost["task"]["operation_state"] == "unknown"
                        assert not lost["task"]["task_completed"]
                        if name == "late_cancel":
                            cancelled = request(client, "POST", task_url + "/cancel")
                            assert cancelled["cancel_result"] == "action_in_flight"
                        if name == "unknown_hidden":
                            httpx.post(
                                fixture_url + "/_control", json={"hide_issues": True}, timeout=10
                            ).raise_for_status()
                            hidden = worker(folder, fixture_url, action, label="hidden")
                            pids.append(hidden["pid"])
                            assert hidden["task"]["lifecycle"] == "reconciliation_required"
                            assert not hidden["task"]["task_completed"]
                            assert stats(fixture_url)["post_counts"] == {action["operation_id"]: 1}
                            httpx.post(
                                fixture_url + "/_control", json={"hide_issues": False}, timeout=10
                            ).raise_for_status()
                    elif name == "two_workers":
                        commands = [
                            command(
                                folder,
                                "worker",
                                "race",
                                fixture_url=fixture_url,
                                task=action["task_id"],
                                output=folder / f"competitor-{i}.json",
                            )
                            for i in range(2)
                        ]
                        children = [
                            OwnedProcess(c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            for c in commands
                        ]
                        try:
                            deadline = time.monotonic() + 25
                            while len(list(folder.glob("race-ready-*"))) < 2:
                                if time.monotonic() > deadline:
                                    raise TimeoutError("Race readiness timeout")
                                time.sleep(0.02)
                            (folder / "race-start").touch()
                            while not any(
                                (folder / f"competitor-{i}.json").exists() for i in range(2)
                            ):
                                if time.monotonic() > deadline:
                                    raise TimeoutError("Race conflict timeout")
                                time.sleep(0.02)
                            assert (folder / "race-claimed").exists()
                            (folder / "race-release").touch()
                            for item in children:
                                assert item.wait(timeout=65) == 0
                                pids.append(item.pid)
                            outcomes = [
                                json.loads((folder / f"competitor-{i}.json").read_text())["task"][
                                    "status"
                                ]
                                for i in range(2)
                            ]
                            assert sorted(outcomes) == ["COMPLETED", "CONFLICT"]
                        finally:
                            for item in children:
                                stop(item)
                    result = worker(folder, fixture_url, action, "recover", label="recovered")
                    pids.append(result["pid"])
                    repeated = worker(folder, fixture_url, action, "recover", label="repeated")
                    pids.append(repeated["pid"])
                    task = assert_views(client, action)
                    assert task["task_completed"] and task["operation_state"] == "succeeded"
                    assert task["native_status"] == "COMPLETED"
                    if name == "late_cancel":
                        assert task["late_cancel"] is True
                    assert stats(fixture_url)["post_counts"] == {action["operation_id"]: 1}
                    replay = client.get(
                        task_url + "/events", headers={"Last-Event-ID": initial["cursor"]}
                    )
                    replay.raise_for_status()
                    assert initial["cursor"] not in [
                        json.loads(s[6:])["event_id"]
                        for s in replay.text.splitlines()
                        if s.startswith("data: ")
                    ]
                snapshot = stats(fixture_url)
                assert all(count <= 1 for count in snapshot["post_counts"].values())
                report = {
                    "scenario": name,
                    "status": "passed",
                    "pids": pids,
                    "action_id": action["action_id"],
                    "approval_id": action["approval_id"],
                    "operation_id": action["operation_id"],
                    "content_hash": action["content_hash"],
                    "task_id": action["task_id"],
                    "native_run_id": task["run_id"],
                    "native_session_id": task["session_id"],
                    "attempt_no": task["attempt_no"],
                    "lifecycle": task["lifecycle"],
                    "task_completed": task["task_completed"],
                    "post_counts": snapshot["post_counts"],
                    "remote_issue_count": len(snapshot["issues"]),
                    "issue_url": task.get("issue_url"),
                }
                (folder / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                assert len(pids) == len(set(pids))
                return report


CASES = (
    "approval_wait",
    "approved_before_dispatch",
    "post_response_lost",
    "after_remote_before_db",
    "two_workers",
    "late_cancel",
    "unknown_hidden",
    "no_write_pending",
    "no_write_rejected",
    "no_write_cancelled",
    "no_write_revoked",
    "no_write_expired",
    "no_write_role_revoked",
)


def run_offline(bundle, manifest, save):
    for name in CASES:
        manifest["phase"] = name
        save()
        print("P2 offline scenario:", name, flush=True)
        result = run_case(bundle / name, name, manifest["execution_id"])
        manifest["scenarios"][name] = result
        save()
    manifest["status"] = "passed"
    manifest["total_remote_posts"] = sum(
        sum(r["post_counts"].values()) for r in manifest["scenarios"].values()
    )
