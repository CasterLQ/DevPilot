"""Fail-closed checks for local acceptance evidence, not a model-quality evaluator."""

import hashlib
import json
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def evidence_entry(path: Path, base: Path) -> dict:
    return {
        "path": path.resolve().relative_to(base.resolve()).as_posix(),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def load_evidence(entry, base):
    relative = Path(entry["path"])
    path = (base / relative).resolve()
    require(
        not relative.is_absolute()
        and ".." not in relative.parts
        and path.is_relative_to(base.resolve()),
        "Evidence path outside bundle",
    )
    require(path.is_file(), "Evidence file missing")
    require(
        hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], "Evidence hash mismatch"
    )
    return json.loads(path.read_text(encoding="utf-8"))


def check_modes(mode, memory_provider, context_provider, http_provider, repository_mode):
    if mode == "offline":
        require(
            (memory_provider, context_provider, http_provider, repository_mode)
            == ("mock", "mock", "mock", "mock"),
            "Offline component mode mismatch",
        )
    elif mode == "live":
        require(
            memory_provider in {"deepseek", "openai"}
            and memory_provider == context_provider == http_provider
            and repository_mode == "github",
            "Live requires real model and GitHub in current artifacts",
        )
    else:
        raise ValueError("Unknown acceptance mode")


def validate_memory(data):
    require(
        data.get("writer_pid")
        and data.get("reader_pid")
        and data["writer_pid"] != data["reader_pid"],
        "Missing independent process evidence",
    )
    reports = data.get("reports", {})
    require(
        set(reports)
        == {"first", "continued", "other_user", "secondary", "after_update", "after_delete"},
        "Missing memory reports",
    )
    first, continued, other, deleted = [
        reports[k] for k in ("first", "continued", "other_user", "after_delete")
    ]
    require(
        all(
            r.get("task_completed") and r.get("route") == "knowledge_only" for r in reports.values()
        ),
        "Memory task not completed on knowledge route",
    )
    require(
        first["task_id"] != continued["task_id"]
        and continued.get("continuation_of") == first["task_id"],
        "Continuation not bound to prior run",
    )
    require(
        first.get("markdown") and continued.get("markdown"),
        "Stored Markdown preference not applied",
    )
    require(
        any(
            p["key"] == "output_format" and p["value"].lower() == "json"
            for p in other.get("applied_preferences", [])
        )
        and "markdown" not in other,
        "Opposite user preference not applied",
    )
    record_id = data.get("deleted_id")
    updated_report = reports["after_update"]
    require(
        any(
            p["key"] == "output_format" and p["value"] == "JSON"
            for p in updated_report.get("applied_preferences", [])
        )
        and "markdown" not in updated_report
        and deleted.get("continuation_of") == updated_report["task_id"],
        "Updated preference or post-delete continuation missing",
    )
    require(
        record_id
        and record_id not in data.get("remaining_ids", [])
        and record_id not in deleted.get("memory_refs", [])
        and "markdown" not in deleted,
        "Deleted preference still applied",
    )
    updates = data.get("updates", [])
    require(
        len(updates) == 2
        and updates[0]["id"] == updates[1]["id"] == record_id
        and updates[1]["version"] > updates[0]["version"]
        and updates[1]["value"] == "JSON",
        "Missing actual update versions",
    )
    buckets = data.get("buckets", {})
    require(set(buckets) == {"a_default", "a_secondary", "b_default"}, "Missing scope buckets")
    reader = data.get("reader_buckets", {})
    require(set(reader) == set(buckets), "Reader did not inspect all scopes")
    for name in buckets:
        require(
            {r["id"]: (r["value"], r["version"]) for r in buckets[name]}
            == {r["id"]: (r["value"], r["version"]) for r in reader[name]},
            "Fresh process memory records changed scope/version",
        )
    contexts = data.get("contexts", {})
    require(set(contexts) == set(reports), "Missing actual context snapshots")
    bindings = data.get("bindings", {})
    require(set(bindings) == set(reports), "Missing durable task scope bindings")
    for name, report in reports.items():
        bucket = (
            "b_default"
            if name == "other_user"
            else "a_secondary"
            if name == "secondary"
            else "a_default"
        )
        project = "secondary" if name == "secondary" else "default"
        user = "p1-user-b" if name == "other_user" else "p1-user-a"
        eligible = {r["id"] for r in reader[bucket]}
        if name == "after_delete":
            eligible.discard(record_id)
        require(
            report.get("project_id") == project
            and contexts[name].get("project_id") == project
            and contexts[name].get("user_id") == user,
            "Actual task/context scope differs",
        )
        require(
            bindings[name].get("task_id") == report["task_id"]
            and bindings[name].get("user_id") == user
            and bindings[name].get("project_id") == project
            and bindings[name].get("session_id"),
            "Durable task scope differs from report/context",
        )
        require(
            set(report.get("memory_refs", [])) <= eligible
            and all(
                set(m.get("memory_ids", [])) <= eligible
                for m in report.get("context_manifest", {}).values()
            )
            and set(contexts[name].get("memory_ids", [])) <= eligible,
            "Foreign or deleted memory injected",
        )
        require(
            contexts[name]["snapshot_ref"] == report["context_manifest"]["Reviewer"]["snapshot_ref"]
            and contexts[name]["memory_ids"]
            == report["context_manifest"]["Reviewer"]["memory_ids"],
            "Snapshot and actual Reviewer references differ",
        )
        require(
            all(
                d.get("project_id") == project
                and d.get("evidence_id", "").startswith("knowledge:" + project + ":")
                for d in report.get("documents", [])
            ),
            "Knowledge task crossed project",
        )
    require(
        bindings["secondary"]["session_id"] != bindings["continued"]["session_id"],
        "Project session identities overlap",
    )
    for name, expected, forbidden in (
        ("continued", "FastAPI", "Django"),
        ("secondary", "Django", "FastAPI"),
    ):
        facts = contexts[name].get("project_facts", [])
        require(
            any(f["key"] == "framework" and f["value"] == expected for f in facts)
            and all(f["value"] != forbidden for f in facts),
            "Actual model context project facts incorrect",
        )
    require(
        not any(p.get("key") == "output_format" for p in deleted.get("applied_preferences", []))
        and not any(
            p.get("key") == "output_format" for p in contexts["after_delete"].get("preferences", [])
        ),
        "Deleted JSON preference remained in actual input",
    )
    a, secondary, b = [buckets[k] for k in ("a_default", "a_secondary", "b_default")]
    require(not ({r["id"] for r in a} & {r["id"] for r in b}), "User memory buckets overlap")
    require(
        any(r["kind"] == "project_fact" and r["value"] == "FastAPI" for r in a)
        and any(r["kind"] == "project_fact" and r["value"] == "Django" for r in secondary),
        "Project facts absent",
    )
    require(
        not ({r["id"] for r in a if r["scope"] == "project"} & {r["id"] for r in secondary}),
        "Project memory buckets overlap",
    )
    docs = data.get("knowledge", {})
    require(
        docs.get("default", {}).get("source")
        == docs.get("secondary_before", {}).get("source")
        == "guide.md",
        "Same-name knowledge evidence missing",
    )
    require(
        docs["default"]["project_id"] == "default"
        and docs["secondary_before"]["project_id"] == "secondary",
        "Knowledge project metadata mismatch",
    )
    require(
        docs["default"]["evidence_id"] != docs["secondary_before"]["evidence_id"]
        and docs["secondary_before"]["content_hash"] != docs["secondary_after"]["content_hash"]
        and docs.get("deleted_hits") == [],
        "Knowledge version or deletion failed",
    )
    require(data.get("stale_snapshot_rejected") is True, "Updated memory snapshot remained valid")


def validate_context(data):
    for flag in (
        "cross_process_rebuild",
        "rebuilt_model_call",
        "protected_preserved",
        "deleted_memory_snapshot_rejected",
        "provider_overflow_rejected",
    ):
        require(data.get(flag) is True, "Context acceptance missing: " + flag)
    require(
        0 < data.get("estimated_tokens", 0) <= data.get("budget", 0) and data.get("actions"),
        "Context budget/actions missing",
    )
    require(
        data.get("native_compression", {}).get("tool_results_compressed", 0) >= 1,
        "Native compression did not execute",
    )


def validate_http(data):
    require(
        data.get("actual_http")
        and data.get("persistence_verified")
        and data.get("scope_denials_verified"),
        "HTTP/SQLite/scope checks missing",
    )
    for key, route in (("knowledge", "knowledge_only"), ("repository", "repo_analysis")):
        result = data.get(key, {})
        require(
            result.get("task_id")
            == result.get("run_id")
            == result.get("content", {}).get("task_id")
            and bool(result.get("task_id")),
            "Task/run identity mismatch",
        )
        report = result["content"]
        require(
            result.get("status") == "COMPLETED"
            and result.get("task_completed")
            and report.get("outcome") == "completed"
            and report.get("route") == route,
            "HTTP business result incomplete",
        )
        events = result.get("events", [])
        require(
            events
            and events[0]["event_type"] == "task_started"
            and events[-1]["event_type"] == "task_completed",
            "Terminal trace missing",
        )
        require(
            all(
                e["task_id"] == result["task_id"]
                and e["session_id"] == result["session_id"]
                and e["user_id"] == result["user_id"]
                and e["project_id"] == result["project_id"]
                for e in events
            ),
            "Trace scope mismatch",
        )
        allowed = set(report.get("evidence_catalog", {}))
        if key == "repository" and data.get("repository_mode") == "mock":
            fixture = data.get("repository_fixture") or {}
            require(fixture.get("mode") == "mock", "Mock repository fixture missing")
            allowed.update(f"mock:issue:{item['id']}" for item in fixture.get("issues", []))
        allowed.update(
            ref
            for event in events
            if event["event_type"] == "tool_completed"
            for ref in event.get("source_refs", [])
        )
        require(
            report.get("issues")
            and all(
                isinstance(i.get("evidence"), list)
                and bool(i["evidence"])
                and set(i["evidence"]) <= allowed
                for i in report["issues"]
            ),
            "Report cites uncollected source",
        )
    repository = data["repository"]
    require(
        data.get("streamed_event_ids") == [e["event_id"] for e in repository["events"]],
        "SSE event/store identity mismatch",
    )
    tools = {
        e["summary"].get("tool")
        for e in repository["events"]
        if e["event_type"] == "tool_completed"
    }
    require(
        {
            "search_project_knowledge",
            "collect_project_evidence",
            "search_project_files",
            "read_project_file",
        }
        <= tools,
        "Actual file/retrieval tools missing",
    )
    if data.get("repository_mode") == "github":
        require(
            {"github_recent_commits", "github_open_issues"} <= tools
            and any(
                ref.startswith("https://github.com/")
                for issue in repository["content"]["issues"]
                for ref in issue["evidence"]
            ),
            "Real GitHub evidence missing",
        )


def validate_feedback(data):
    require(
        data.get("model_mode") == "controlled_mock",
        "Forced feedback must be labeled controlled_mock",
    )
    report = data.get("report", {})
    require(
        report.get("outcome") == "insufficient_evidence"
        and report.get("task_completed") is False
        and report.get("review_rounds") == 2
        and report.get("supplemental_rounds") == 1,
        "Feedback bound/business verdict missing",
    )
    require(
        data.get("review_calls") == 2 and data.get("supplement_queries") == ["missing policy"],
        "Feedback did not execute exactly once",
    )
    mcp = data.get("mcp", {})
    require(
        {"search_project_files", "read_project_file", "github_recent_commits", "github_open_issues"}
        <= set(mcp.get("discovered", {})),
        "Actual MCP discovery schema missing",
    )
    require(
        mcp.get("search", {}).get("matches")
        and mcp.get("read", {}).get("content")
        and mcp.get("denied", {}).get("error") == "access_denied",
        "Actual MCP calls/boundary missing",
    )


def verify_manifest(manifest, base):
    require(manifest.get("status") == "passed", "Acceptance did not pass")
    require(
        set(manifest.get("evidence", {})) == {"memory", "context", "http", "feedback"},
        "Incomplete evidence manifest",
    )
    data = {name: load_evidence(entry, base) for name, entry in manifest["evidence"].items()}
    try:
        validate_memory(data["memory"])
        validate_context(data["context"])
        validate_http(data["http"])
        validate_feedback(data["feedback"])
        check_modes(
            manifest["mode"],
            data["memory"]["provider"],
            data["context"]["provider"],
            data["http"]["model_mode"],
            data["http"]["repository_mode"],
        )
        expected_modes = {
            "memory_model": data["memory"]["provider"],
            "context_model": data["context"]["provider"],
            "http_model": data["http"]["model_mode"],
            "repository": data["http"]["repository_mode"],
            "forced_feedback": data["feedback"]["model_mode"],
            "embedding": "real_local",
            "mcp": "real_stdio",
            "persistence": "real_sqlite",
            "http_sse": "real_localhost",
        }
        require(
            manifest.get("component_modes") == expected_modes,
            "Component mode labels contradict artifacts",
        )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed acceptance artifact") from exc
    return data
