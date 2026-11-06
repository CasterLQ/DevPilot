"""Single approved real Issue; preserved preparation and read-back, never blind write retries."""

import json
import os
from pathlib import Path

import httpx
from dotenv import dotenv_values
from p2_common import configuration
from p2_offline import approve, assert_views, child, command, identity, propose, request, server

from devpilot.config import ROOT
from devpilot.governance.execution import ExecutionStore
from devpilot.governance.store import content_hash


def write_token(allow_shared_token):
    # Explicit local configuration prevents an empty inherited test environment
    # from hiding the user's newly saved .env. No values leave this process.
    values = dotenv_values(ROOT / ".env")
    token = values.get("GITHUB_WRITE_TOKEN") or os.environ.get("GITHUB_WRITE_TOKEN", "")
    if not token and allow_shared_token:
        token = values.get("GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise ValueError("GITHUB_WRITE_TOKEN is required; shared token use must be explicit")
    return token


def github_client(token):
    return httpx.Client(
        base_url="https://api.github.com",
        timeout=25,
        follow_redirects=False,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "DevPilot-P2-acceptance",
        },
    )


def remote_issues(client, repository):
    response = client.get(f"/repos/{repository}/issues", params={"state": "all", "per_page": 100})
    if response.status_code != 200:
        raise RuntimeError("GitHub issue read failed with HTTP " + str(response.status_code))
    if "next" in response.links:
        raise ValueError("Acceptance repository must have at most one page of issues")
    return response.json()


def run_live(
    output,
    bundle,
    manifest,
    save,
    repository,
    prepare_only,
    approve_action,
    expected_hash,
    *,
    previous=None,
    allow_shared_token=False,
):
    token = write_token(allow_shared_token)
    env = os.environ.copy()
    env["P2_WRITE_TOKEN"] = token
    manifest.update(
        repository=repository,
        credential_mode="user_authorized_shared_pat"
        if allow_shared_token
        else "dedicated_write_token",
    )
    with github_client(token) as github:
        response = github.get("/repos/" + repository)
        if response.status_code != 200:
            raise ValueError(
                "GitHub repository preflight failed with HTTP " + str(response.status_code)
            )
        repo = response.json()
        if not repo.get("private") or not repo.get("has_issues"):
            raise ValueError(
                "Live acceptance requires a private test repository with Issues enabled"
            )
        if repo["full_name"] != repository:
            raise ValueError("Repository identity must match its canonical full_name")
        baseline = remote_issues(github, repository)
        manifest["repository_preflight"] = {
            "private": True,
            "has_issues": True,
            "url": repo["html_url"],
        }
        if prepare_only:
            if approve_action or expected_hash:
                raise ValueError("Preparation does not approve an action")
            case = bundle / "live"
            case.mkdir()
            (case / "config.json").write_text(
                json.dumps(
                    {
                        "mode": "live",
                        "repository": repository,
                        "execution_id": manifest["execution_id"],
                    }
                ),
                encoding="utf-8",
            )
            setup = command(case, "setup", output=case / "setup.json")
            child(setup, env=env, timeout=45)
            owner = identity(case, "requester")
            reviewer = identity(case, "reviewer")
            manifest["phase"] = "prepare_negative_controls"
            save()
            with server(case, env=env) as (api, url):
                with httpx.Client(base_url=url, headers=owner, timeout=45) as client:
                    controls = []
                    for state in ("pending", "rejected", "revoked", "expired"):
                        action = propose(client, "live-no-write-" + state)
                        if state == "pending":
                            request(
                                client, "POST", f"/devpilot/tasks/{action['task_id']}/resume", 409
                            )
                        elif state == "rejected":
                            request(
                                client,
                                "POST",
                                f"/devpilot/approvals/{action['approval_id']}/decision",
                                headers=reviewer,
                                json={"decision": "reject", "expected_version": 1},
                            )
                        elif state == "revoked":
                            request(
                                client,
                                "POST",
                                f"/devpilot/approvals/{action['approval_id']}/revoke",
                                json={"expected_version": 1},
                            )
                        else:
                            args = command(
                                case,
                                "worker",
                                "deadline",
                                task=action["task_id"],
                                output=case / "expired.json",
                            )
                            child(args, env=env, timeout=45)
                        task = request(client, "GET", f"/devpilot/tasks/{action['task_id']}")
                        assert not task["task_completed"] and task["operation_state"] == "prepared"
                        controls.append(
                            {
                                "scenario": state,
                                "action_id": action["action_id"],
                                "operation_id": action["operation_id"],
                                "lifecycle": task["lifecycle"],
                            }
                        )
                    action = propose(client, "live-approved-action")
                    assert action["native_status"] == "PAUSED" and not action["task_completed"]
                    preview = client.get(
                        "/devpilot/approvals/" + action["approval_id"], headers=reviewer
                    )
                    preview.raise_for_status()
                    after = remote_issues(github, repository)
                    assert {i["id"] for i in baseline} == {i["id"] for i in after}
                    (case / "preview.json").write_text(
                        json.dumps(action, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                    (case / "preview.md").write_text(
                        f"# Exact live Issue preview\n\nRepository: {repository}\n\nAction: {action['action_id']}\n\n"
                        f"Hash: {action['content_hash']}\n\nTitle: {action['payload']['title']}\n\n"
                        f"Body:\n\n{action['payload']['body']}\n\nRisk: {action['payload']['risk']}\n",
                        encoding="utf-8",
                    )
                    manifest.update(
                        status="awaiting_approval",
                        phase="human_approval",
                        prepared_case=str(case),
                        preview=action,
                        negative_controls=controls,
                        baseline_issue_ids=[i["id"] for i in baseline],
                        preparation_pid=api.pid,
                        source_mode="controlled_governance_fixture",
                    )
                    save()
            return
        if not previous or not approve_action or not expected_hash:
            raise ValueError("Prepare first, then approve this exact action_id and expected_hash")
        from accept_p2 import validate_approval

        preview = previous["preview"]
        validate_approval(preview, approve_action, expected_hash, repository)
        case = Path(previous["prepared_case"]).resolve()
        if not case.is_relative_to(output.parent) or not case.joinpath("state.db").is_file():
            raise ValueError("Prepared state must remain inside this evidence directory")
        store = ExecutionStore(configuration(case).db_file)
        stored = store.get_action(approve_action)
        if (
            stored["content_hash"] != expected_hash
            or content_hash(stored["payload"]) != expected_hash
        ):
            raise ValueError("Frozen action differs from reviewed preview")
        manifest.update(
            prepared_case=str(case),
            preview=preview,
            negative_controls=previous["negative_controls"],
            preparation_pid=previous["preparation_pid"],
            baseline_issue_ids=previous["baseline_issue_ids"],
            approval_binding={"action_id": approve_action, "expected_hash": expected_hash},
        )
        owner = identity(case, "requester")
        reviewer = identity(case, "reviewer")
        manifest["phase"] = "approve_and_dispatch"
        save()
        with server(case, env=env) as (api, url):
            with httpx.Client(base_url=url, headers=owner, timeout=80) as client:
                current = request(client, "GET", "/devpilot/actions/" + approve_action)
                if current["execution_state"] == "pending":
                    approve(client, reviewer, current)
                task = request(client, "POST", f"/devpilot/tasks/{preview['task_id']}/resume")
                if not task["task_completed"]:
                    # No POST retry: this endpoint only performs fixed GET reconciliation.
                    task = request(
                        client, "POST", f"/devpilot/tasks/{preview['task_id']}/reconcile", json={}
                    )
                assert task["task_completed"] and task["operation_state"] == "succeeded"
                task = assert_views(client, preview)
                issue = github.get(f"/repos/{repository}/issues/{task['issue_number']}")
                issue.raise_for_status()
                verified = issue.json()
                assert (
                    verified["title"] == stored["payload"]["title"]
                    and verified["body"] == stored["payload"]["body"]
                )
                manifest["execution_pid"] = api.pid
                assert api.pid != manifest["preparation_pid"]
        # A new API process repeats both logical proposal and resume of exactly this task.
        manifest["phase"] = "restart_and_repeat"
        save()
        with server(case, env=env) as (api, url):
            with httpx.Client(base_url=url, headers=owner, timeout=80) as client:
                repeated = propose(client, "live-approved-action")
                assert repeated["action_id"] == approve_action
                again = request(client, "POST", f"/devpilot/tasks/{preview['task_id']}/resume")
                assert again["issue_number"] == task["issue_number"]
                assert_views(client, preview)
                manifest["repeated_pid"] = api.pid
        issues = remote_issues(github, repository)
        marker = "<!-- devpilot-operation:" + stored["operation_id"] + " -->"
        matches = [i for i in issues if marker in (i.get("body") or "")]
        assert len(matches) == 1 and matches[0]["number"] == task["issue_number"]
        after_ids = {i["id"] for i in issues}
        assert after_ids - set(manifest["baseline_issue_ids"]) == {verified["id"]}
        manifest.update(
            status="passed",
            phase="complete",
            task_result=task,
            issue_url=task["issue_url"],
            remote_matching_issue_count=1,
            remote_new_issue_count=1,
        )
        # Keep a read-back artifact with only fields relevant to the exact approved payload.
        (bundle / "remote-issue.json").write_text(
            json.dumps(
                {k: verified[k] for k in ("id", "number", "html_url", "title", "body")},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
