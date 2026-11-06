import importlib.util
import json

from devpilot.config import ROOT


def load_dataset():
    # Reuse the P3.0 release anchor without changing frozen files or copying its rules.
    path = ROOT / "scripts/validate_p3_dataset.py"
    spec = importlib.util.spec_from_file_location("p3_frozen_validator", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    directory = ROOT / "evals/p3_v1"
    validated = module.validate_dataset(directory)
    data = {
        name: json.loads((directory / (name + ".json")).read_text(encoding="utf-8"))
        for name in ("cases", "corpus", "rubric", "protocol", "manifest")
    }
    data["sources"] = {s["id"]: s for s in data["corpus"]["sources"]}
    data["validation"] = validated
    return data


def runtime_case(case, sources, protocol):
    allowed = case["inputs"]["available_sources"]
    supplemental = {
        source_id for step in case["steps"] for source_id in step.get("available_after_search", [])
    }
    return {
        "id": case["id"],
        "scope": case["scope"],
        "subject": case["subject"],
        "steps": [
            {
                **{key: value for key, value in step.items() if key != "candidate"},
                **(
                    {"candidate": {"text": step["candidate"]["text"]}}
                    if "candidate" in step
                    else {}
                ),
            }
            for step in case["steps"]
        ],
        "fault": case["fault"],
        "sources": [
            {
                key: sources[source_id][key]
                for key in ("id", "kind", "project_id", "owner_id", "content")
            }
            for source_id in sorted(set(allowed) | supplemental)
        ],
        "initial_source_ids": allowed,
        "context_scenarios": protocol["context_scenarios"],
        "settings": {**protocol["settings"], **case["settings"]},
        "limits": protocol["limits"],
    }
