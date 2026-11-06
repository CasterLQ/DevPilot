import copy
import hashlib

import pytest
from test_p31_scoring import record, sign


def metadata(case, frozen):
    from devpilot.evaluation.dataset import runtime_case

    runtime = runtime_case(case, frozen["sources"], frozen["protocol"])
    row = {key: None for key in frozen["protocol"]["metadata_required"]}
    row.update(
        dataset_hash=frozen["validation"]["manifest_sha256"],
        corpus_hash=frozen["manifest"]["files"]["corpus.json"],
        provider="deepseek",
        requested_model="deepseek-flash",
        prompt_hashes={"Reviewer": "a" * 64},
        source_hashes={
            s["id"]: hashlib.sha256(s["content"].encode()).hexdigest() for s in runtime["sources"]
        },
        lock_hash="b" * 64,
        settings=runtime["settings"],
        start_time="2026-11-05T00:00:00+00:00",
        code_hashes={"module": "c" * 64},
        case_split=case["split"],
        scope=case["scope"],
        calls=[],
        provider_attempts=0,
        sdk_max_retries=0,
        execution_status="succeeded",
    )
    return row


def test_source_free_overflow_probe_has_complete_metadata():
    from devpilot.evaluation.dataset import load_dataset
    from devpilot.evaluation.scoring import complete_metadata

    frozen = load_dataset()
    case = next(c for c in frozen["cases"] if c["id"] == "CX-03")
    row = metadata(case, frozen)
    assert row["source_hashes"] == {}
    assert complete_metadata(row, case, frozen) is True


@pytest.mark.parametrize("change", ["missing", "wrong_hash", "extra_source", "not_mapping"])
def test_source_metadata_must_match_the_actual_frozen_materials(change):
    from devpilot.evaluation.dataset import load_dataset
    from devpilot.evaluation.scoring import complete_metadata

    frozen = load_dataset()
    case = next(c for c in frozen["cases"] if c["id"] == "CX-01")
    row = metadata(case, frozen)
    assert complete_metadata(row, case, frozen) is True
    if change == "missing":
        row["source_hashes"] = {}
    elif change == "wrong_hash":
        key = next(iter(row["source_hashes"]))
        row["source_hashes"][key] = "0" * 64
    elif change == "extra_source":
        row["source_hashes"]["foreign-source"] = "1" * 64
    else:
        row["source_hashes"] = "present"
    assert complete_metadata(row, case, frozen) is False


def test_missing_citation_does_not_erase_other_pairs_but_still_fails_the_gate():
    from devpilot.evaluation import scoring
    from devpilot.evaluation.dataset import load_dataset

    frozen = load_dataset()
    cases = [next(c for c in frozen["cases"] if c["id"] == cid) for cid in ("RT-01", "GR-01")]
    rows = [record(case) for case in cases]
    rows[0]["observations"]["result"]["issues"] = []
    reviews = {f"{case['id']}:1": sign(scoring, row, case) for case, row in zip(cases, rows)}
    batch = {
        "mode": "mock_smoke",
        "planned": [{"case_id": c["id"], "repetition": 1} for c in cases],
    }
    report = scoring.summarize(batch, rows, reviews, frozen)
    assert scoring.evaluate(rows[0], cases[0], reviews["RT-01:1"])["citation_precision"] == 0
    assert report["metrics"]["citation_precision"] == 1
    assert report["metric_coverage"]["required_citation_cases_missing"] == 1
    assert report["gate_observations"]["citation_precision"] is False


def test_no_supported_pairs_remains_zero_and_pending_is_not_success():
    from devpilot.evaluation import scoring
    from devpilot.evaluation.dataset import load_dataset

    frozen = load_dataset()
    case = frozen["cases"][0]
    row = record(case)
    batch = {"mode": "mock_smoke", "planned": [{"case_id": case["id"], "repetition": 1}]}
    assert scoring.summarize(batch, [row], {}, frozen)["metrics"]["citation_precision"] is None
    review = sign(scoring, row, case)
    review["items"]["citation:0:0"]["value"] = False
    assert (
        scoring.summarize(batch, [row], {f"{case['id']}:1": review}, frozen)["metrics"][
            "citation_precision"
        ]
        == 0
    )
    no_citations = copy.deepcopy(row)
    no_citations["observations"]["result"]["issues"] = []
    assert (
        scoring.summarize(batch, [no_citations], {}, frozen)["metrics"]["citation_precision"] == 0
    )
