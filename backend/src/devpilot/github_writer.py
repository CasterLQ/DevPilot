"""Fixed-endpoint GitHub Issue dispatch and read-only reconciliation."""

import time
from urllib.parse import urlsplit

import httpx

from devpilot.governance.contracts import ConflictError
from devpilot.governance.execution import ExecutionStore


class GithubIssueWriter:
    def __init__(
        self,
        database,
        repository,
        token,
        *,
        base_url="https://api.github.com",
        fixture=False,
        transport=None,
        clock=time.time,
        sleep=time.sleep,
    ):
        if not token:
            raise ValueError("A dedicated GitHub write token is required")
        if not fixture and base_url != "https://api.github.com":
            raise ValueError("Production writer uses the fixed official GitHub API")
        if fixture and (urlsplit(base_url).hostname not in {"127.0.0.1", "localhost"}):
            raise ValueError("Fixture writer must use localhost")
        self.store = ExecutionStore(database, clock=clock)
        self.repository, self.token = repository, token
        self.base_url, self.transport, self.sleep = base_url, transport, sleep

    def _headers(self):
        return {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "DevPilot-governed-writer",
        }

    def _url(self, suffix=""):
        return f"{self.base_url}/repos/{self.repository}/issues{suffix}"

    @staticmethod
    def _match(action, issue):
        if not isinstance(issue, dict):
            return False
        payload = action["payload"]
        return (
            issue.get("title") == payload["title"]
            and issue.get("body") == payload["body"]
            and "pull_request" not in issue
            and type(issue.get("number")) is int
            and issue["number"] > 0
            and issue.get("html_url")
            == f"https://github.com/{payload['repository']}/issues/{issue['number']}"
        )

    def _get(self, client, url, params=None):
        for attempt in range(2):
            try:
                response = client.get(url, params=params, headers=self._headers())
                if response.status_code == 200:
                    return response.json()
                if response.status_code in {401, 403, 404}:
                    return None
                if response.status_code not in {429, 500, 502, 503, 504}:
                    return None
                delay = response.headers.get("Retry-After", "0.2")
            except (httpx.HTTPError, ValueError):
                delay = "0.2"
            if attempt == 0:
                try:
                    self.sleep(min(max(float(delay), 0), 2))
                except ValueError:
                    self.sleep(0.2)
        return None

    def _verify_number(self, client, action, number):
        issue = self._get(client, self._url(f"/{number}"))
        return issue if self._match(action, issue) else None

    def dispatch(self, action_id, permit):
        # The permit is consumed before any network operation, even before a timeout.
        action = self.store.consume(action_id, permit, self.repository)
        operation_id = action["operation_id"]
        payload = action["payload"]
        try:
            with httpx.Client(
                timeout=10, follow_redirects=False, transport=self.transport
            ) as client:
                response = client.post(
                    self._url(),
                    headers=self._headers(),
                    json={"title": payload["title"], "body": payload["body"]},
                )
                if response.status_code == 201:
                    candidate = response.json()
                    number = candidate.get("number") if isinstance(candidate, dict) else None
                    issue = (
                        self._verify_number(client, action, number)
                        if type(number) is int and number > 0
                        else None
                    )
                    if issue:
                        self.store.record_result(
                            operation_id, "succeeded", number=number, url=issue["html_url"]
                        )
                        return self.store.operation(operation_id)
                elif response.status_code in {400, 401, 403, 404, 422}:
                    return self.store.record_result(
                        operation_id, "failed", error_code="github_rejected"
                    )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        return self.store.record_result(operation_id, "unknown", error_code="remote_result_unknown")

    def reconcile(self, action_id, issue_number=None):
        action = self.store.get_action(action_id)
        if action["payload"]["repository"] != self.repository:
            raise ConflictError("Repository mismatch")
        operation = self.store.operation(action["operation_id"])
        if operation["state"] == "succeeded":
            return operation
        if operation["state"] not in {"dispatching", "unknown"}:
            raise ConflictError("Operation was never dispatched")
        with httpx.Client(timeout=10, follow_redirects=False, transport=self.transport) as client:
            if issue_number is not None:
                if type(issue_number) is not int or issue_number < 1:
                    raise ValueError("Invalid issue number")
                issue = self._verify_number(client, action, issue_number)
                matches = [issue] if issue else []
            else:
                issues = self._get(client, self._url(), {"state": "all", "per_page": 100})
                matches = (
                    [item for item in issues if self._match(action, item)]
                    if isinstance(issues, list)
                    else []
                )
            if len(matches) == 1:
                issue = matches[0]
                return self.store.record_result(
                    action["operation_id"],
                    "succeeded",
                    number=issue["number"],
                    url=issue["html_url"],
                )
        return self.store.record_result(
            action["operation_id"], "unknown", error_code="reconciliation_required"
        )
