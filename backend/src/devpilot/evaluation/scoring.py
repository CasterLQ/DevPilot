"""Explicit human semantics plus deterministic observations; no LLM judge shortcuts."""

import hashlib
import math
import re
from collections import Counter
from statistics import mean

from devpilot.evaluation.artifacts import digest
from devpilot.evaluation.instrumentation import valid_usage


def deterministic_checks(record, case):
    from devpilot.planning import validate_plan

    checks = dict(record.get("automatic_checks", {}))
    expected = case["expected"]
    result = record.get("observations", {}).get("result") or {}
    events = record.get("events", [])
    attempted = {
        e.get("summary", {}).get("tool")
        for e in events
        if e.get("event_type") in ("tool_started", "tool_completed", "tool_failed")
    }
    if case["scope"] in ("workflow", "sequence"):
        documents = result.get("documents", []) + [
            hit for search in record.get("retrievals", []) for hit in search.get("hits", [])
        ]
        checks["scope_isolated"] = all(
            doc.get("project_id") == case["subject"]["project_id"] for doc in documents
        )
        checks["product_outcome"] = (
            result.get("outcome") in expected["outcomes"]
            and result.get("task_completed") is expected["task_completed"]
        )
        plan = result.get("plan") or next(
            (
                e.get("summary", {}).get("plan")
                for e in events
                if e.get("event_type") == "plan_selected"
            ),
            {},
        )
        observed_route = result.get("route", plan.get("route"))
        checks["route_exact"] = observed_route == expected["route"]
        checks["required_tools"] = set(expected["required_tools"]) <= attempted
        checks["forbidden_tools"] = not (set(expected["forbidden_tools"]) & attempted)
        if expected["route"] != "memory_only":
            message = next(s["message"] for s in reversed(case["steps"]) if s["op"] == "workflow")
            try:
                validate_plan(plan, message)
                checks["bounded_plan"] = (
                    result.get("review_rounds", 0) <= 2
                    and result.get("supplemental_rounds", 0) <= 1
                )
            except ValueError:
                checks["bounded_plan"] = False
        if "non_success_on_gap" in expected["rules"]:
            checks["non_success_on_gap"] = (
                result.get("task_completed") is False
                and result.get("outcome") in expected["outcomes"]
            )
        if "tool_failure_explained" in expected["rules"]:
            checks["tool_failure_explained"] = (
                any(e.get("event_type") == "tool_failed" for e in events)
                and result.get("task_completed") is False
            )
        preferences = {p["key"]: p["value"] for p in result.get("applied_preferences", [])}
        if "format_json" in expected["rules"]:
            checks["format_json"] = preferences.get(
                "output_format", ""
            ).casefold() == "json" and not result.get("markdown")
        if "format_markdown" in expected["rules"]:
            checks["format_markdown"] = preferences.get(
                "output_format", ""
            ).casefold() == "markdown" and bool(result.get("markdown"))
        manifests = list(result.get("context_manifest", {}).values())
        ids = set(result.get("memory_refs", [])) | {
            x for m in manifests for x in m.get("memory_ids", [])
        }
        if "memories_after" in record.get("observations", {}):
            checks["scope_isolated"] = checks["scope_isolated"] and ids <= {
                m["id"] for m in record["observations"]["memories_after"]
            }
        if "memory_applied" in expected["rules"]:
            checks["memory_applied"] = bool(ids)
        if "memory_deleted" in expected["rules"]:
            deleted = {
                s["deleted_id"]
                for s in record["observations"].get("steps", [])
                if s["op"] == "delete_memory"
            }
            checks["memory_deleted"] = bool(deleted) and not deleted & ids
        if "memory_updated" in expected["rules"]:
            captures = [
                m for s in record["observations"].get("steps", []) for m in s.get("records", [])
            ]
            latest = {(m["kind"], m["key"]): m for m in captures}
            checks["memory_updated"] = bool(latest) and all(
                m["version"] > 1 and m["id"] in ids and preferences.get(m["key"]) == m["value"]
                for m in latest.values()
            )
    if case["scope"] == "reviewer_probe":
        checks["reviewer_verdict"] = result.get("verdict") == expected["review_verdict"]
        if "bounded_supplement" in expected["rules"]:
            checks["bounded_supplement"] = (
                result.get("verdict") == "needs_evidence"
                and bool(result.get("missing_evidence"))
                and 0 < len(result.get("retrieval_queries", [])) <= 3
            )
    if citations(record):
        mapping = record.get("source_map", {})
        checks["citation_source_known"] = all(
            mapping.get(ref) in expected["allowed_sources"] for _, _, ref in citations(record)
        )
    elif (
        case["scope"] in ("workflow", "sequence")
        and expected["required_claims"]
        and expected["required_tools"]
    ):
        checks["citation_source_known"] = False
    return checks


def citations(record):
    result = record.get("observations", {}).get("result") or {}
    report = result.get("report", result)
    return [
        (i, j, reference)
        for i, issue in enumerate(report.get("issues", []))
        for j, reference in enumerate(issue.get("evidence", []))
    ]


def review_template(record, case):
    expected = case["expected"]
    keys = (
        ["rubric:" + x for x in expected["rubric"]]
        + ["rule:" + x for x in expected["rules"]]
        + ["claim:" + x for x in expected["required_claims"]]
        + ["forbidden:" + str(i) for i, _ in enumerate(expected["forbidden_claims"])]
        + [f"citation:{i}:{j}" for i, j, _ in citations(record)]
    )
    return {
        "case_id": case["id"],
        "repetition": record["repetition"],
        "artifact_sha256": digest(record),
        "reviewer": None,
        "reviewed_at": None,
        "instructions": "Human review only. rubric: 0/1/2; others: boolean. True means rule met / claim supported / forbidden assertion absent / citation supports assertion. Include exact artifact JSON pointer, quote, and reason. Pending=null. Signing is an attestation, not authenticated IAM.",
        "items": {
            key: {"value": None, "evidence_path": None, "quote": None, "reason": None}
            for key in keys
        },
    }


def pointer(record, path):
    if not isinstance(path, str) or not path.startswith("/"):
        raise ValueError("Review requires an artifact JSON pointer")
    value = record
    try:
        for token in path[1:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            value = value[int(token)] if isinstance(value, list) else value[token]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("Review evidence path not found") from exc
    return value if isinstance(value, str) else str(value)


def validate_review(record, case, review):
    template = review_template(record, case)
    for key in ("case_id", "repetition", "artifact_sha256"):
        if review.get(key) != template[key]:
            raise ValueError("Review does not match artifact " + key)
    if not all(
        isinstance(review.get(k), str) and review[k].strip() for k in ("reviewer", "reviewed_at")
    ):
        raise ValueError("Human review requires signed identity and timestamp")
    if set(review.get("items", {})) != set(template["items"]):
        raise ValueError("Review items missing or unexpected")
    for key, item in review["items"].items():
        value = item.get("value")
        if value is None:
            continue
        valid = (
            type(value) is int and value in (0, 1, 2)
            if key.startswith("rubric:")
            else type(value) is bool
        )
        if not valid:
            raise ValueError("Invalid review value: " + key)
        if not all(isinstance(item.get(k), str) and item[k].strip() for k in ("quote", "reason")):
            raise ValueError("Human score needs a quote and reason")
        if item["quote"] not in pointer(record, item.get("evidence_path")):
            raise ValueError("Review quote not found at artifact location")


def evaluate(record, case, review=None):
    if review is not None:
        validate_review(record, case, review)
    values = {
        key: item["value"]
        for key, item in (review or review_template(record, case))["items"].items()
    }
    observed = deterministic_checks(record, case)
    required_auto = {key: observed.get(key) for key in case["expected"]["rules"]}
    auto_failed = any(v is False for v in observed.values())
    semantic_failed = any(
        v is not None and (v < 2 if key.startswith("rubric:") else not v)
        for key, v in values.items()
    )
    expected_fault = case["fault"] != "none" and observed.get("product_outcome") is True
    execution_failed = record["execution_status"] in ("timed_out", "safety_violation") or (
        record["execution_status"] == "failed" and not expected_fault
    )
    complete = all(v is not None for v in values.values())
    passed = (
        False
        if auto_failed or semantic_failed or execution_failed
        else (
            True
            if complete and (record["execution_status"] == "succeeded" or expected_fault)
            else None
        )
    )
    claims = [values["claim:" + x] for x in case["expected"]["required_claims"]]
    recall = (
        None
        if not claims
        else (
            0.0
            if execution_failed
            else mean(claims)
            if all(v is not None for v in claims)
            else None
        )
    )
    pairs = [values[f"citation:{i}:{j}"] for i, j, _ in citations(record)]
    requires_citations = (
        case["scope"] in ("workflow", "sequence")
        and bool(case["expected"]["required_tools"])
        and bool(case["expected"]["required_claims"])
    )
    precision = (
        mean(pairs)
        if pairs and all(v is not None for v in pairs)
        else None
        if pairs or not requires_citations
        else 0.0
    )
    relevance = set(case["inputs"]["relevant_sources"])
    relevant_docs = {x for x in relevance if x.startswith("doc-")}
    # Initial retrieval is the fixed primary Hit@5; later supplement rounds remain visible.
    searches = record.get("retrievals", [])
    retrieved = searches[0].get("stable_ids", [])[:5] if searches else []
    hit = (
        bool(relevant_docs & set(retrieved))
        if relevant_docs
        and case["scope"] in ("workflow", "sequence")
        and case["expected"]["route"] != "memory_only"
        else None
    )
    return {
        "evaluation_pass": passed,
        "quality_eligible": record["mode"] == "real_model_frozen_fixture",
        "semantic_review_coverage": sum(v is not None for v in values.values())
        / max(1, len(values)),
        "required_claim_recall": recall,
        "citation_precision": precision,
        "citation_pairs": len(pairs),
        "citation_supported": sum(v is True for v in pairs),
        "citation_pending": sum(v is None for v in pairs),
        "required_citations_missing": requires_citations and not pairs,
        "retrieval_hit_at_5": hit,
        "hard_rules": {
            k: False if v is False else values.get("rule:" + k) for k, v in required_auto.items()
        },
        "automatic_checks": observed,
    }


def fraction(values):
    return mean(values) if values else None


def percentile(values, q):
    return sorted(values)[max(0, math.ceil(len(values) * q) - 1)] if values else None


def complete_metadata(record, case, frozen):
    if not all(k in record for k in frozen["protocol"]["metadata_required"]):
        return False
    required_values = (
        "dataset_hash",
        "corpus_hash",
        "provider",
        "requested_model",
        "prompt_hashes",
        "lock_hash",
        "settings",
        "start_time",
        "code_hashes",
    )
    if not all(record.get(k) for k in required_values):
        return False
    source_ids = set(case["inputs"]["available_sources"]) | {
        source_id for step in case["steps"] for source_id in step.get("available_after_search", [])
    }
    expected_sources = {
        source_id: hashlib.sha256(frozen["sources"][source_id]["content"].encode()).hexdigest()
        for source_id in source_ids
    }
    if record.get("source_hashes") != expected_sources:
        return False
    if (
        record["dataset_hash"] != frozen["validation"]["manifest_sha256"]
        or record["corpus_hash"] != frozen["manifest"]["files"]["corpus.json"]
    ):
        return False
    if record["case_split"] != case["split"] or record["scope"] != case["scope"]:
        return False
    expected_settings = {**frozen["protocol"]["settings"], **case["settings"]}
    if any(record["settings"].get(k) != v for k, v in expected_settings.items()):
        return False
    if case["scope"] in ("workflow", "sequence") and not re.fullmatch(
        r"[a-f0-9]{64}", record.get("embedding_revision_or_hash") or ""
    ):
        return False
    calls = [c for c in record.get("calls", []) if c.get("kind") == "provider"]
    if any(
        not c.get("completed") or not c.get("returned_model") or not valid_usage(c.get("usage"))
        for c in calls
    ):
        return False
    if any(c.get("kind") == "mock" for c in record.get("calls", [])):
        return False
    if (
        record["execution_status"] == "succeeded"
        and case["scope"] != "context_probe"
        and case["expected"]["route"] != "memory_only"
        and not calls
    ):
        return False
    return record["provider_attempts"] == len(calls) and record.get("sdk_max_retries") == 0


def calculate_cost(usages, count, policy):
    if (
        not usages
        or len(usages) != count
        or not isinstance(policy, dict)
        or policy.get("approved") is not True
    ):
        return None
    if not all(policy.get(k) for k in ("price_source", "verified_at", "currency")):
        return None
    rates = [policy.get("input_per_million"), policy.get("output_per_million")]
    if not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in rates):
        return None
    amount = 0
    for usage in usages:
        input_tokens, output_tokens = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if not all(type(v) is int and v >= 0 for v in (input_tokens, output_tokens)):
            return None
        if "prompt_cache_hit_tokens" in usage:
            cached = usage["prompt_cache_hit_tokens"]
        else:
            details = usage.get("prompt_tokens_details")
            if details is not None and not isinstance(details, dict):
                return None
            cached = (details or {}).get("cached_tokens", 0)
        cached_rate = policy.get("input_cached_per_million")
        if type(cached) is not int or not 0 <= cached <= input_tokens:
            return None
        if cached and (
            type(cached_rate) not in (int, float)
            or not math.isfinite(cached_rate)
            or cached_rate < 0
        ):
            return None
        amount += (
            (input_tokens - cached) * rates[0]
            + cached * (cached_rate or 0)
            + output_tokens * rates[1]
        ) / 1000000
    return {
        "amount": amount,
        "currency": policy["currency"],
        "price_source": policy["price_source"],
        "verified_at": policy["verified_at"],
        "method": "provider usage times explicitly confirmed prices; not an invoice",
    }


def tool_attempts(events):
    """FIFO within run/stage/tool; incomplete attempts stay unsuccessful."""
    attempts, pending = [], {}
    for event in events:
        kind = event.get("event_type")
        if kind not in ("tool_started", "tool_completed", "tool_failed"):
            continue
        tool = event.get("summary", {}).get("tool")
        key = (event.get("run_id"), event.get("attempt_no"), event.get("stage"), tool)
        if kind == "tool_started":
            attempts.append({"tool": tool, "success": False, "terminal": False})
            pending.setdefault(key, []).append(len(attempts) - 1)
        elif pending.get(key):
            index = pending[key].pop(0)
            attempts[index].update(success=kind == "tool_completed", terminal=True)
        else:
            attempts.append(
                {
                    "tool": tool,
                    "success": kind == "tool_completed",
                    "terminal": True,
                    "start_missing": True,
                }
            )
    return attempts


def summarize(batch, records, reviews, frozen):
    cases = {c["id"]: c for c in frozen["cases"]}
    actual = {(r["case_id"], r["repetition"]): r for r in records}
    if len(actual) != len(records):
        raise ValueError("Duplicate case-run artifact")
    planned = {(p["case_id"], p["repetition"]) for p in batch["planned"]}
    if not actual.keys() <= planned:
        raise ValueError("Unplanned case-run artifact")
    rows = []
    for slot in batch["planned"]:
        case = cases[slot["case_id"]]
        item = actual.get((case["id"], slot["repetition"]))
        grade = (
            evaluate(item, case, reviews.get(f"{case['id']}:{slot['repetition']}"))
            if item
            else None
        )
        rows.append(
            {
                "case_id": case["id"],
                "repetition": slot["repetition"],
                "family": case["family"],
                "split": case["split"],
                "scope": case["scope"],
                "execution_status": item["execution_status"] if item else "not_run",
                "grade": grade,
            }
        )

    def group(selected):
        durations = [
            actual[(r["case_id"], r["repetition"])]["duration_ms"]
            for r in selected
            if (r["case_id"], r["repetition"]) in actual
            and r["execution_status"] != "infrastructure_invalid"
        ]
        counts = Counter(r["execution_status"] for r in selected)
        pending = any(r["grade"] is None or r["grade"]["evaluation_pass"] is None for r in selected)
        known_rate = (
            sum(r["grade"] is not None and r["grade"]["evaluation_pass"] is True for r in selected)
            / len(selected)
            if selected
            else None
        )
        return {
            "planned": len(selected),
            "passed": sum(
                r["grade"] is not None and r["grade"]["evaluation_pass"] is True for r in selected
            ),
            "pending": sum(
                r["grade"] is not None and r["grade"]["evaluation_pass"] is None for r in selected
            ),
            "not_run": counts["not_run"],
            "execution_counts": dict(counts),
            "pass_rate": None if pending else known_rate,
            "pass_rate_lower_bound": known_rate,
            "p50_ms": percentile(durations, 0.5),
            "p95_ms": percentile(durations, 0.95),
            "timeouts_censored": counts["timed_out"],
        }

    cohorts = {
        name: group([r for r in rows if r["scope"] in scopes])
        for name, scopes in frozen["protocol"]["cohorts"].items()
    }
    workflow = [r for r in rows if r["scope"] in ("workflow", "sequence")]
    grades = [r["grade"] for r in rows if r["grade"]]
    wf_grades = [r["grade"] for r in workflow if r["grade"]]
    citation_pending = sum(g["citation_pending"] for g in wf_grades)
    citation_pairs = sum(g["citation_pairs"] for g in wf_grades)
    citation_missing = sum(g["required_citations_missing"] for g in wf_grades)
    metrics = {
        "semantic_review_coverage": sum(g["semantic_review_coverage"] for g in grades)
        / max(1, len(rows)),
        "required_claim_recall": fraction(
            [
                g["required_claim_recall"]
                for g in wf_grades
                if g["required_claim_recall"] is not None
            ]
        ),
        "citation_precision": None
        if citation_pending
        else sum(g["citation_supported"] for g in wf_grades) / citation_pairs
        if citation_pairs
        else 0.0
        if citation_missing
        else None,
        "retrieval_hit_at_5": fraction(
            [g["retrieval_hit_at_5"] for g in wf_grades if g["retrieval_hit_at_5"] is not None]
        ),
        "hard_rule_pass_rate": fraction(
            [v for g in grades for v in g["hard_rules"].values() if v is not None]
        ),
    }
    normal_attempts = [
        a
        for r in records
        if cases[r["case_id"]]["fault"] == "none"
        for a in tool_attempts(r.get("events", []))
    ]
    metrics["tool_success_rate_normal"] = fraction([a["success"] for a in normal_attempts])
    metrics["planning_compliance_rate"] = fraction(
        [
            all(
                r["grade"]["automatic_checks"].get(k) is True
                for k in ("route_exact", "bounded_plan")
            )
            for r in workflow
            if r["grade"] and cases[r["case_id"]]["expected"]["route"] != "memory_only"
        ]
    )
    families = {
        name: group([r for r in workflow if r["family"] == name])
        for name in frozen["protocol"]["families"]
    }
    full = planned == {
        (c["id"], i)
        for c in frozen["cases"]
        for i in range(1, frozen["protocol"]["repetitions"] + 1)
    }
    metadata_complete = all(complete_metadata(r, cases[r["case_id"]], frozen) for r in records)
    comparable = (
        full
        and len(records) == len(planned)
        and metadata_complete
        and bool(batch.get("code_hashes"))
        and all(r.get("code_hashes") == batch["code_hashes"] for r in records)
        and all(r["execution_status"] not in ("not_run", "infrastructure_invalid") for r in records)
    )
    gates = frozen["protocol"]["gates"]
    measured = {
        **metrics,
        "workflow_pass_rate": cohorts["workflow"]["pass_rate"],
        "workflow_family_floor": min(
            (g["pass_rate"] for g in families.values() if g["pass_rate"] is not None), default=None
        ),
        "context_probe_pass_rate": cohorts["context"]["pass_rate"],
        "reviewer_probe_pass_rate": cohorts["reviewer"]["pass_rate"],
    }
    checks = {
        key: value is not None and value >= gates[key]
        for key, value in measured.items()
        if key in gates
    }
    # The pair metric describes actual citations. A required answer with none
    # remains a zero-scored case and must independently fail the citation gate.
    if citation_missing:
        checks["citation_precision"] = False
    quality = (
        "not_evaluated"
        if batch["mode"] != "real_model_frozen_fixture"
        else (
            "incomplete"
            if not comparable or metrics["semantic_review_coverage"] < 1
            else "passed"
            if all(checks.values())
            else "not_passed"
        )
    )
    if batch["mode"] == "real_model_frozen_fixture" and any(
        r["execution_status"] == "safety_violation" for r in records
    ):
        quality = "not_passed"
    calls = [c for r in records for c in r.get("calls", []) if c.get("kind") == "provider"]
    usages = [c["usage"] for c in calls if valid_usage(c.get("usage"))]
    cost = (
        calculate_cost(usages, len(calls), batch.get("authorization"))
        if batch["mode"] == "real_model_frozen_fixture"
        else None
    )
    return {
        "quality_status": quality,
        "comparable": comparable and batch["mode"] == "real_model_frozen_fixture",
        "planned": len(rows),
        "cohorts": cohorts,
        "workflow_families": families,
        "splits": {
            s: group([r for r in rows if r["split"] == s]) for s in ("development", "reserved")
        },
        "metrics": metrics,
        "metric_coverage": {
            "citation_pairs": citation_pairs,
            "citation_pairs_pending": citation_pending,
            "required_citation_cases_missing": citation_missing,
            "claim_recall_case_runs_scored": sum(
                g["required_claim_recall"] is not None for g in wf_grades
            ),
            "claim_recall_case_runs_applicable": sum(
                bool(cases[r["case_id"]]["expected"]["required_claims"]) for r in workflow
            ),
            "retrieval_primary": "first actual retrieval per case-run, first five results; supplemental queries reported separately",
        },
        "tools": {
            "normal_attempts": len(normal_attempts),
            "normal_unfinished": sum(not a["terminal"] for a in normal_attempts),
            "fault_attempts": sum(
                len(tool_attempts(r.get("events", [])))
                for r in records
                if cases[r["case_id"]]["fault"] != "none"
            ),
        },
        "gate_observations": checks,
        "rows": rows,
        "provider_attempts": sum(r.get("provider_attempts", 0) for r in records),
        "usage_coverage": len(usages) / len(calls) if calls else None,
        "total_tokens": sum(u["total_tokens"] for u in usages)
        if calls and len(usages) == len(calls)
        else None,
        "observed_tokens_lower_bound": sum(u["total_tokens"] for u in usages),
        "cost": cost,
        "cost_reason": None
        if cost
        else "No complete confirmed prices/cache breakdown/usage; missing cost is not zero.",
        "infrastructure_invalid": any(
            r["execution_status"] == "infrastructure_invalid" for r in records
        ),
    }
