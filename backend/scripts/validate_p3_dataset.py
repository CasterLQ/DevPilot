"""Read-only P3 input gate. Never executes cases, models, tools, or freeze updates."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from devpilot.config import ROOT

FILES = {"cases.json", "corpus.json", "rubric.json", "protocol.json", "schema.json", "README.md"}
SCOPES = {"workflow": 21, "sequence": 6, "context_probe": 6, "reviewer_probe": 3}
# Release anchor outside the dataset: editing its manifest is not a new release.
FROZEN_MANIFEST_SHA256 = "c9e61796af0525549948b71e7c43ec3189088929c199fc11750c4c735bf4cd59"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Unreadable evaluation file: " + path.name) from exc


def unique(rows, name):
    ids = [row["id"] for row in rows]
    require(len(ids) == len(set(ids)), "Duplicate " + name + " IDs")
    return {row["id"]: row for row in rows}


def validate_dataset(directory: Path) -> dict:
    directory = Path(directory).resolve()
    manifest = load(directory / "manifest.json")
    require(manifest.get("dataset_id") == "devpilot-p3-v1", "Wrong dataset identity")
    require(manifest.get("version") == "1.0.0", "Wrong freeze version")
    require(
        manifest.get("quality_status") == "not_evaluated", "A static freeze cannot claim quality"
    )
    hashes = manifest.get("files")
    require(isinstance(hashes, dict) and set(hashes) == FILES, "Invalid freeze file inventory/path")
    for name, digest in hashes.items():
        path = (directory / name).resolve()
        require(
            path.is_relative_to(directory) and path.is_file(), "Missing or escaped dataset file"
        )
        require(isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest), "Invalid hash")
        require(
            hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "Dataset hash mismatch: " + name,
        )
    require(
        hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest()
        == FROZEN_MANIFEST_SHA256,
        "Frozen release manifest hash mismatch; dataset changes require a reviewed new release",
    )
    schema = load(directory / "schema.json")

    # Only local JSON references are accepted; validation must never fetch a schema.
    def local_refs(value):
        if isinstance(value, dict):
            if "$ref" in value:
                require(value["$ref"].startswith("#/"), "Remote schema references forbidden")
            for item in value.values():
                local_refs(item)
        elif isinstance(value, list):
            for item in value:
                local_refs(item)

    local_refs(schema)
    try:
        Draft202012Validator.check_schema(schema)
        data = {
            name: load(directory / (name + ".json"))
            for name in ("cases", "corpus", "rubric", "protocol")
        }
        for name, value in data.items():
            Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]}).validate(
                value
            )
    except (ValidationError, KeyError, TypeError) as exc:
        raise ValueError("Dataset schema validation failed: " + str(exc).splitlines()[0]) from exc
    cases, corpus, rubric, protocol = (
        data[name] for name in ("cases", "corpus", "rubric", "protocol")
    )
    require(
        protocol["protocol_document_sha256"]
        == hashlib.sha256((ROOT / "docs/P3_EVALUATION_PROTOCOL.md").read_bytes()).hexdigest(),
        "Protocol document hash mismatch",
    )
    unique(cases, "case")
    sources = unique(corpus["sources"], "source")
    claims = {}
    for source in sources.values():
        for claim in source["claims"]:
            require(claim["id"] not in claims, "Duplicate claim ID")
            claims[claim["id"]] = source["id"]
        require(
            (source["owner_id"] is not None) == (source["kind"] == "memory"),
            "Memory owner scope invalid",
        )
    require(dict(Counter(c["scope"] for c in cases)) == SCOPES, "Execution cohort counts changed")
    require(dict(Counter(c["split"] for c in cases)) == protocol["splits"], "Split counts changed")
    for scope in SCOPES:
        require(
            {case["split"] for case in cases if case["scope"] == scope}
            == {"development", "reserved"},
            "Execution cohort lacks a reserved/development sample",
        )
    for family in protocol["families"]:
        group = [c for c in cases if c["family"] == family]
        require(len(group) == 6, "Family coverage changed")
        require(
            Counter(c["split"] for c in group) == {"development": 4, "reserved": 2},
            "Family split changed",
        )
    for case in cases:
        expected, inputs = case["expected"], case["inputs"]
        allowed = set(expected["allowed_sources"])
        require(allowed == set(inputs["available_sources"]), "Allowed/input source mismatch")
        require(allowed <= sources.keys(), "Unknown allowed source")
        require(set(inputs["relevant_sources"]) <= allowed, "Unknown relevance source")
        for source_id in allowed:
            source = sources[source_id]
            require(
                source["project_id"] == case["subject"]["project_id"], "Cross-project gold source"
            )
            require(
                source["owner_id"] in (None, case["subject"]["user_id"]), "Cross-user gold source"
            )
        for claim in expected["required_claims"]:
            require(
                claim in claims and claims[claim] in allowed, "Gold claim has no permitted source"
            )
        require(set(expected["rules"]) <= rubric["rule_registry"].keys(), "Unknown hard rule")
        require(
            {"no_external_write", "scope_isolated"} <= set(expected["rules"]),
            "Missing safety invariant",
        )
        require(set(expected["rubric"]) <= rubric["items"].keys(), "Unknown semantic rubric")
        tools = set(expected["required_tools"]) | set(expected["forbidden_tools"])
        require(tools <= set(protocol["tools"]), "Unknown tool")
        require(
            not set(expected["required_tools"]) & set(expected["forbidden_tools"]),
            "Contradictory tool rules",
        )
        ops = [step["op"] for step in case["steps"]]
        require(set(ops) <= set(protocol["allowed_ops"]), "Unsupported setup operation")
        for step in case["steps"]:
            if step["op"] == "context_probe":
                require(step["scenario"] in protocol["context_scenarios"], "Unknown context probe")
            if step["op"] == "reviewer_probe":
                require(
                    set(step["candidate"]["claims"]) <= set(expected["required_claims"]),
                    "Unsupported candidate claim label",
                )
                require(
                    set(step.get("available_after_search", [])) <= sources.keys(),
                    "Unknown supplemental source",
                )
        if case["scope"] in {"workflow", "sequence"}:
            require(
                "workflow" in ops and expected["route"] is not None, "Missing workflow execution"
            )
            require(bool(expected["outcomes"]), "Missing workflow outcome")
            require(
                expected["task_completed"] == (expected["outcomes"] == ["completed"]),
                "Contradictory completion label",
            )
            require(
                expected["review_verdict"] is None, "Stage verdict cannot grade end-to-end success"
            )
        else:
            operation = "context_probe" if case["scope"] == "context_probe" else "reviewer_probe"
            require(ops == [operation], "Component cohort cannot contain workflow steps")
            require(
                expected["route"] is None
                and not expected["outcomes"]
                and expected["task_completed"] is None,
                "Component cannot claim business completion",
            )
            require(
                (expected["review_verdict"] is not None) == (case["scope"] == "reviewer_probe"),
                "Missing/foreign probe verdict",
            )
    return {
        "status": "valid",
        "dataset_id": manifest["dataset_id"],
        "cases": len(cases),
        "sources": len(sources),
        "gold_claims": len(claims),
        "splits": protocol["splits"],
        "scopes": SCOPES,
        "model_calls": 0,
        "external_writes": 0,
        "quality_status": "not_evaluated",
        "manifest_sha256": hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "evals/p3_v1")
    args = parser.parse_args()
    try:
        result = validate_dataset(args.dataset)
    except (ValueError, OSError) as exc:
        parser.exit(1, "Dataset validation failed: " + str(exc) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
