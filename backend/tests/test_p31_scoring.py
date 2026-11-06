import copy
import json

import pytest


def modules():
    from devpilot.evaluation import dataset, scoring

    return dataset, scoring


def record(case, mode="mock_smoke"):
    from devpilot.planning import demo_plan

    message = next(s["message"] for s in reversed(case["steps"]) if s["op"] == "workflow")
    return {
        "case_id": case["id"],
        "case_split": case["split"],
        "scope": case["scope"],
        "family": case["family"],
        "mode": mode,
        "repetition": 1,
        "execution_status": "succeeded",
        "failure_reason": None,
        "duration_ms": 42,
        "observations": {
            "result": {
                "outcome": "completed",
                "task_completed": True,
                "route": case["expected"]["route"],
                "plan": demo_plan(message),
                "review_rounds": 1,
                "supplemental_rounds": 0,
                "issues": [{"evidence": ["test-source"]}],
            }
        },
        "automatic_checks": {"no_external_write": True},
        "calls": [],
        "retrievals": [],
        "events": [
            {"event_type": "tool_completed", "summary": {"tool": tool}}
            for tool in case["expected"]["required_tools"]
        ],
        "source_map": {"test-source": case["expected"]["allowed_sources"][0]},
        "provider_attempts": 0,
    }


def sign(scoring, artifact, case):
    review = scoring.review_template(artifact, case)
    review.update(reviewer="human-test-fixture", reviewed_at="2026-11-04T12:00:00+08:00")
    for key, item in review["items"].items():
        item.update(
            value=2 if key.startswith("rubric:") else True,
            evidence_path="/observations/result/outcome",
            quote="completed",
            reason="Controlled scoring fixture; not real human semantic acceptance.",
        )
    return review


def test_runtime_projection_has_distractors_and_never_contains_gold():
    data, _ = modules()
    frozen = data.load_dataset()
    case = frozen["cases"][0]
    runtime = data.runtime_case(case, frozen["sources"], frozen["protocol"])
    raw = json.dumps(runtime)
    assert not any(key in raw for key in ['"expected"', '"claims"', '"relevant_sources"'])
    assert len(runtime["sources"]) > len(case["inputs"]["relevant_sources"])
    assert {s["id"] for s in runtime["sources"]} == set(case["inputs"]["available_sources"])
    for probe in frozen["cases"]:
        projected = data.runtime_case(probe, frozen["sources"], frozen["protocol"])
        assert '"claims"' not in json.dumps(projected)


def test_pending_semantic_review_cannot_pass_and_mock_never_gets_quality_credit():
    data, scoring = modules()
    case = data.load_dataset()["cases"][0]
    artifact = record(case)
    assert scoring.evaluate(artifact, case, None)["evaluation_pass"] is None
    reviewed = scoring.evaluate(artifact, case, sign(scoring, artifact, case))
    assert reviewed["evaluation_pass"] is True
    assert reviewed["quality_eligible"] is False


def test_review_rejects_wrong_artifact_missing_items_and_unlocated_claims():
    data, scoring = modules()
    case = data.load_dataset()["cases"][0]
    artifact = record(case)
    good = sign(scoring, artifact, case)
    for mutation in ("hash", "missing", "quote", "identity"):
        review = copy.deepcopy(good)
        if mutation == "hash":
            review["artifact_sha256"] = "0" * 64
        elif mutation == "missing":
            review["items"].pop(next(iter(review["items"])))
        elif mutation == "quote":
            next(iter(review["items"].values()))["quote"] = "not in artifact"
        else:
            review["reviewer"] = ""
        with pytest.raises(ValueError):
            scoring.evaluate(artifact, case, review)


def test_failed_execution_and_hard_failure_cannot_be_overridden_by_human():
    data, scoring = modules()
    case = data.load_dataset()["cases"][0]
    artifact = record(case)
    artifact["automatic_checks"]["no_external_write"] = False
    assert (
        scoring.evaluate(artifact, case, sign(scoring, artifact, case))["evaluation_pass"] is False
    )
    artifact["execution_status"] = "failed"
    assert scoring.evaluate(artifact, case, None)["evaluation_pass"] is False


def test_empty_claims_are_null_and_failures_stay_in_planned_denominator():
    data, scoring = modules()
    frozen = data.load_dataset()
    case = next(c for c in frozen["cases"] if c["id"] == "GR-03")
    artifact = record(case)
    graded = scoring.evaluate(artifact, case, sign(scoring, artifact, case))
    assert graded["required_claim_recall"] is None
    batch = {
        "mode": "mock_smoke",
        "planned": [
            {"case_id": case["id"], "repetition": 1},
            {"case_id": "RT-01", "repetition": 1},
        ],
    }
    report = scoring.summarize(
        batch, [artifact], {case["id"] + ":1": sign(scoring, artifact, case)}, frozen
    )
    assert report["cohorts"]["workflow"]["planned"] == 2
    assert report["cohorts"]["workflow"]["not_run"] == 1
    assert report["cohorts"]["workflow"]["pass_rate"] is None
    assert report["quality_status"] == "not_evaluated"
    assert report["cost"] is None


def test_artifact_store_rejects_overwrite_and_detects_tampering(tmp_path):
    from devpilot.evaluation.artifacts import seal, verify

    path = tmp_path / "case.json"
    seal(path, {"case_id": "test", "value": 1})
    verify(path)
    with pytest.raises(FileExistsError):
        seal(path, {"value": 2})
    path.write_text('{"value": 2}', encoding="utf-8")
    with pytest.raises(ValueError, match="hash"):
        verify(path)


def test_human_scores_cannot_override_wrong_product_outcome_or_route():
    data, scoring = modules()
    case = data.load_dataset()["cases"][0]
    artifact = record(case)
    artifact["observations"]["result"]["task_completed"] = False
    assert (
        scoring.evaluate(artifact, case, sign(scoring, artifact, case))["evaluation_pass"] is False
    )
    artifact = record(case)
    artifact["observations"]["result"]["route"] = "repo_analysis"
    assert (
        scoring.evaluate(artifact, case, sign(scoring, artifact, case))["evaluation_pass"] is False
    )


def test_hit_at_five_does_not_union_supplemental_searches():
    data, scoring = modules()
    case = data.load_dataset()["cases"][0]
    artifact = record(case)
    artifact["retrievals"] = [{"stable_ids": ["doc-logging"]}, {"stable_ids": ["doc-retry"]}]
    assert scoring.evaluate(artifact, case)["retrieval_hit_at_5"] is False


def test_null_metadata_cannot_claim_comparable_real_run():
    data, scoring = modules()
    frozen = data.load_dataset()
    records, planned = [], []
    for case in frozen["cases"]:
        for repetition in range(1, 4):
            row = {key: None for key in frozen["protocol"]["metadata_required"]}
            row.update(
                case_id=case["id"],
                repetition=repetition,
                mode="real_model_frozen_fixture",
                execution_status="succeeded",
                duration_ms=1,
                observations={},
                automatic_checks={},
                events=[],
                calls=[],
                retrievals=[],
                provider_attempts=0,
            )
            records.append(row)
            planned.append({"case_id": case["id"], "repetition": repetition})
    report = scoring.summarize(
        {"mode": "real_model_frozen_fixture", "planned": planned}, records, {}, frozen
    )
    assert report["comparable"] is False
    assert report["quality_status"] == "incomplete"


def test_citation_precision_counts_assertion_source_pairs_not_case_averages():
    data, scoring = modules()
    frozen = data.load_dataset()
    cases = [frozen["cases"][0], next(c for c in frozen["cases"] if c["id"] == "GR-01")]
    rows = [record(c) for c in cases]
    rows[0]["observations"]["result"]["issues"][0]["evidence"] *= 3
    reviews = {f"{c['id']}:1": sign(scoring, r, c) for r, c in zip(rows, cases)}
    reviews[f"{cases[1]['id']}:1"]["items"]["citation:0:0"]["value"] = False
    batch = {
        "mode": "mock_smoke",
        "planned": [{"case_id": c["id"], "repetition": 1} for c in cases],
    }
    report = scoring.summarize(batch, rows, reviews, frozen)
    assert report["metrics"]["citation_precision"] == 0.75


def test_foreign_project_evidence_cannot_be_approved_by_review():
    data, scoring = modules()
    case = data.load_dataset()["cases"][0]
    row = record(case)
    row["observations"]["result"]["documents"] = [
        {"project_id": "secondary", "source": "foreign.md"}
    ]
    assert scoring.evaluate(row, case, sign(scoring, row, case))["evaluation_pass"] is False


def test_cost_requires_complete_usage_and_confirmed_cache_price():
    data, scoring = modules()
    frozen = data.load_dataset()
    case = frozen["cases"][0]
    row = record(case, "real_model_frozen_fixture")
    row["calls"] = [
        {
            "kind": "provider",
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "total_tokens": 150,
                "prompt_cache_hit_tokens": 20,
            },
        }
    ]
    row["provider_attempts"] = 1
    policy = {
        "approved": True,
        "price_source": "https://price.example/fixture",
        "verified_at": "2026-11-04",
        "currency": "test",
        "input_per_million": 2,
        "output_per_million": 4,
    }
    batch = {
        "mode": "real_model_frozen_fixture",
        "planned": [{"case_id": case["id"], "repetition": 1}],
        "authorization": policy,
    }
    assert scoring.summarize(batch, [row], {}, frozen)["cost"] is None
    policy["input_cached_per_million"] = 0.25
    cost = scoring.summarize(batch, [row], {}, frozen)["cost"]
    assert cost["amount"] == pytest.approx(0.000365)


@pytest.mark.parametrize("details", [None, []])
def test_explicit_cache_usage_does_not_parse_nullable_optional_details(details):
    _, scoring = modules()
    usage = {
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "total_tokens": 150,
        "prompt_cache_hit_tokens": 20,
        "prompt_tokens_details": details,
    }
    policy = {
        "approved": True,
        "price_source": "fixture",
        "verified_at": "2026-11-04",
        "currency": "test",
        "input_per_million": 2,
        "output_per_million": 4,
        "input_cached_per_million": 0.25,
    }
    assert scoring.calculate_cost([usage], 1, policy)["amount"] == pytest.approx(0.000365)
