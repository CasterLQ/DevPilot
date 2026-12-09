"""Bounded read-only GitHub REST adapter. Repository is trusted configuration, not tool input."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

import httpx

from devpilot_engine.analysis.guardrails import (
    redact_secrets,
    sanitize_untrusted_text,
)

MAX_PR_FILES = 30
MAX_PATCH_CHARS_PER_FILE = 8192
MAX_TOTAL_PATCH_CHARS = 65536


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
    return redact_secrets(text)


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

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "DevPilot-readonly",
        }
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        return headers

    def _get_json(self, path: str, params: dict | None = None, *, max_bytes: int = 1024 * 1024):
        code = "unavailable"
        for attempt in range(2):
            try:
                with httpx.Client(
                    timeout=10, follow_redirects=False, transport=self.transport
                ) as client:
                    with client.stream(
                        "GET",
                        f"https://api.github.com/repos/{self.repository}/{path}",
                        params=params or {},
                        headers=self._headers(),
                    ) as response:
                        status = response.status_code
                        if status == 429 or (
                            status == 403
                            and (
                                response.headers.get("x-ratelimit-remaining") == "0"
                                or "retry-after" in response.headers
                            )
                        ):
                            return None, tool_error("rate_limited")
                        if 300 <= status < 500:
                            return None, tool_error("access_denied")
                        if status >= 500:
                            code = "unavailable"
                        elif status != 200:
                            return None, tool_error("unavailable")
                        else:
                            data = bytearray()
                            for chunk in response.iter_bytes(chunk_size=65536):
                                data.extend(chunk)
                                if len(data) > max_bytes:
                                    return None, tool_error("unavailable")
                            return json.loads(data), None
            except httpx.TimeoutException:
                code = "timeout"
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                code = "unavailable"
            if attempt == 0:
                time.sleep(self.backoff)
        return None, tool_error(code)

    def _read(self, endpoint, limit):
        if type(limit) is not int or not 1 <= limit <= 20:
            return tool_error("invalid_arguments")
        params: dict = {"per_page": limit}
        if endpoint == "issues":
            params.update(state="open", sort="updated", direction="desc")
        elif endpoint == "pulls":
            params.update(state="open", sort="updated", direction="desc")
        rows, err = self._get_json(endpoint, params)
        if err is not None:
            return err
        if not isinstance(rows, list):
            return tool_error("unavailable")
        try:
            return self._normalize(endpoint, rows[:limit])
        except (ValueError, KeyError, TypeError):
            return tool_error("unavailable")

    def _normalize(self, endpoint, rows):
        items = []
        alerts = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Malformed GitHub record")
            if endpoint == "commits":
                sha = row["sha"]
                if not re.fullmatch(r"[a-fA-F0-9]{40,64}", sha):
                    raise ValueError("Malformed SHA")
                url = f"https://github.com/{self.repository}/commit/{sha}"
                msg, findings = sanitize_untrusted_text(row["commit"]["message"], url, 500)
                alerts.extend(f.to_dict() for f in findings)
                items.append(
                    {
                        "sha": sha,
                        "message": msg,
                        "source": url,
                        "url": url,
                    }
                )
            elif endpoint == "issues" and "pull_request" not in row and row.get("state") == "open":
                number = row["number"]
                if type(number) is not int or number < 1:
                    raise ValueError("Malformed issue number")
                url = f"https://github.com/{self.repository}/issues/{number}"
                title, f1 = sanitize_untrusted_text(row["title"], url, 250)
                body, f2 = sanitize_untrusted_text(row.get("body"), url, 1000)
                alerts.extend(f.to_dict() for f in (*f1, *f2))
                items.append(
                    {
                        "id": number,
                        "title": title,
                        "body": body,
                        "state": "open",
                        "source": url,
                        "url": url,
                    }
                )
            elif endpoint == "pulls" and row.get("state") == "open":
                number = row["number"]
                if type(number) is not int or number < 1:
                    raise ValueError("Malformed PR number")
                url = f"https://github.com/{self.repository}/pull/{number}"
                title, f1 = sanitize_untrusted_text(row["title"], url, 250)
                body, f2 = sanitize_untrusted_text(row.get("body"), url, 1500)
                alerts.extend(f.to_dict() for f in (*f1, *f2))
                head = row.get("head") if isinstance(row.get("head"), dict) else {}
                base = row.get("base") if isinstance(row.get("base"), dict) else {}
                items.append(
                    {
                        "number": number,
                        "title": title,
                        "body": body,
                        "state": "open",
                        "head_ref": safe_text(head.get("ref"), 120),
                        "base_ref": safe_text(base.get("ref"), 120),
                        "source": url,
                        "url": url,
                    }
                )
        result = {
            "mode": "github",
            "repository": self.repository,
            "items": items,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "limited_sample": True,
        }
        if alerts:
            result["security_alerts"] = alerts[:20]
        return result

    def recent_commits(self, limit=5):
        return self._read("commits", limit)

    def open_issues(self, limit=5):
        return self._read("issues", limit)

    def open_pull_requests(self, limit=5):
        return self._read("pulls", limit)

    def pull_request_detail(self, pr_number: int) -> dict:
        if type(pr_number) is not int or pr_number < 1 or pr_number > 10_000_000:
            return tool_error("invalid_arguments")

        pr_data, err = self._get_json(f"pulls/{pr_number}")
        if err is not None:
            return err
        if not isinstance(pr_data, dict):
            return tool_error("unavailable")

        files_data, err = self._get_json(
            f"pulls/{pr_number}/files",
            params={"per_page": MAX_PR_FILES},
            max_bytes=2 * 1024 * 1024,
        )
        if err is not None:
            return err
        if not isinstance(files_data, list):
            return tool_error("unavailable")

        url = f"https://github.com/{self.repository}/pull/{pr_number}"
        alerts: list[dict] = []
        title, f1 = sanitize_untrusted_text(pr_data.get("title"), url, 250)
        body, f2 = sanitize_untrusted_text(pr_data.get("body"), url, 3000)
        alerts.extend(f.to_dict() for f in (*f1, *f2))

        head = pr_data.get("head") if isinstance(pr_data.get("head"), dict) else {}
        base = pr_data.get("base") if isinstance(pr_data.get("base"), dict) else {}

        files: list[dict] = []
        total_patch_chars = 0
        for item in files_data[:MAX_PR_FILES]:
            if not isinstance(item, dict) or not isinstance(item.get("filename"), str):
                continue
            fname = item["filename"]
            file_source = f"{url}#file:{fname}"
            raw_patch = item.get("patch") or ""
            remaining = max(0, MAX_TOTAL_PATCH_CHARS - total_patch_chars)
            budget = min(MAX_PATCH_CHARS_PER_FILE, remaining)
            patch, pf = sanitize_untrusted_text(raw_patch, file_source, budget)
            alerts.extend(f.to_dict() for f in pf)
            total_patch_chars += len(patch)
            files.append(
                {
                    "filename": fname,
                    "status": safe_text(item.get("status"), 32),
                    "additions": int(item.get("additions") or 0),
                    "deletions": int(item.get("deletions") or 0),
                    "patch": patch,
                    "patch_truncated": len(raw_patch) > len(patch),
                    "source": file_source,
                }
            )

        result = {
            "mode": "github",
            "repository": self.repository,
            "number": pr_number,
            "title": title,
            "body": body,
            "state": safe_text(pr_data.get("state"), 32),
            "head_ref": safe_text(head.get("ref"), 120),
            "base_ref": safe_text(base.get("ref"), 120),
            "source": url,
            "url": url,
            "files": files,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
        if alerts:
            result["security_alerts"] = alerts[:20]
        return result
