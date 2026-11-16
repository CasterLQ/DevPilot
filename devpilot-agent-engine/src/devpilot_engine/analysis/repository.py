"""Bounded read-only GitHub REST adapter. Repository is trusted configuration, not tool input."""

import json
import re
import time
from datetime import datetime, timezone

import httpx


def tool_error(code):
    return {
        "error": code,
        "message": {
            "invalid_arguments": "Invalid tool arguments",
            "access_denied": "Resource access denied",
            "timeout": "Read-only operation timed out",
            "unavailable": "Read-only service unavailable",
            "rate_limited": "GitHub rate limit reached",
        }.get(code, "Tool failed"),
        "retryable": code in {"timeout", "unavailable", "rate_limited"},
    }


def safe_text(value, limit):
    text = str(value or "")[:limit]
    text = re.sub(r"(?i)(?:bearer\s+)[a-z0-9._-]+|sk-[a-z0-9_-]{12,}", "[REDACTED]", text)
    return text


class RepositoryReader:
    def __init__(self, repository: str, token: str = "", transport=None, backoff=0.2):
        if not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", repository
        ) or repository.split("/")[-1] in {".", ".."}:
            raise ValueError("Invalid configured GitHub repository")
        self.repository = repository
        self.token = token
        self.transport = transport
        self.backoff = backoff

    def _read(self, endpoint, limit):
        if type(limit) is not int or not 1 <= limit <= 20:
            return tool_error("invalid_arguments")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "DevPilot-readonly",
        }
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        for attempt in range(2):
            try:
                with httpx.Client(
                    timeout=10, follow_redirects=False, transport=self.transport
                ) as client:
                    params = {"per_page": limit}
                    if endpoint == "issues":
                        params.update(state="open", sort="updated", direction="desc")
                    with client.stream(
                        "GET",
                        f"https://api.github.com/repos/{self.repository}/{endpoint}",
                        params=params,
                        headers=headers,
                    ) as response:
                        status = response.status_code
                        if status == 429 or (
                            status == 403
                            and (
                                response.headers.get("x-ratelimit-remaining") == "0"
                                or "retry-after" in response.headers
                            )
                        ):
                            return tool_error("rate_limited")
                        if 300 <= status < 500:
                            return tool_error("access_denied")
                        if status >= 500:
                            code = "unavailable"
                        elif status != 200:
                            return tool_error("unavailable")
                        else:
                            data = bytearray()
                            for chunk in response.iter_bytes(chunk_size=65536):
                                data.extend(chunk)
                                if len(data) > 1024 * 1024:
                                    return tool_error("unavailable")
                            rows = json.loads(data)
                            if not isinstance(rows, list):
                                return tool_error("unavailable")
                            return self._normalize(endpoint, rows[:limit])
            except httpx.TimeoutException:
                code = "timeout"
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                code = "unavailable"
            if attempt == 0:
                time.sleep(self.backoff)
        return tool_error(code)

    def _normalize(self, endpoint, rows):
        items = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Malformed GitHub record")
            if endpoint == "commits":
                sha = row["sha"]
                if not re.fullmatch(r"[a-fA-F0-9]{40,64}", sha):
                    raise ValueError("Malformed SHA")
                url = f"https://github.com/{self.repository}/commit/{sha}"
                items.append(
                    {
                        "sha": sha,
                        "message": safe_text(row["commit"]["message"], 500),
                        "source": url,
                        "url": url,
                    }
                )
            elif "pull_request" not in row and row.get("state") == "open":
                number = row["number"]
                if type(number) is not int or number < 1:
                    raise ValueError("Malformed issue number")
                url = f"https://github.com/{self.repository}/issues/{number}"
                items.append(
                    {
                        "id": number,
                        "title": safe_text(row["title"], 250),
                        "body": safe_text(row.get("body"), 1000),
                        "state": "open",
                        "source": url,
                        "url": url,
                    }
                )
        return {
            "mode": "github",
            "repository": self.repository,
            "items": items,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "limited_sample": True,
        }

    def recent_commits(self, limit=5):
        return self._read("commits", limit)

    def open_issues(self, limit=5):
        return self._read("issues", limit)
