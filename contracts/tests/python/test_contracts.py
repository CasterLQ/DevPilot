import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
CASES = json.loads((ROOT / "v1" / "cases.json").read_text(encoding="utf-8"))


def wire(case):
    if "wire" in case:
        data = case["wire"].encode("utf-8")
    elif "wire_hex" in case:
        data = bytes.fromhex(case["wire_hex"])
    else:
        data = (ROOT / "v1" / case["file"]).read_bytes()
        if case.get("changes") or case.get("remove"):
            value = copy.deepcopy(json.loads(data))
            for dotted, replacement in case.get("changes", {}).items():
                parent = value
                parts = dotted.split(".")
                for part in parts[:-1]:
                    parent = parent[part]
                parent[parts[-1]] = replacement
            for dotted in case.get("remove", []):
                parent = value
                parts = dotted.split(".")
                for part in parts[:-1]:
                    parent = parent[part]
                del parent[parts[-1]]
            data = json.dumps(value, ensure_ascii=False).encode("utf-8")
    if "pad_to_bytes" in case:
        assert len(data) <= case["pad_to_bytes"]
        data += b" " * (case["pad_to_bytes"] - len(data))
    return data


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_wire_contract(case):
    from devpilot_contracts import ContractError, ContractValidator

    validator = ContractValidator(ROOT / "v1")
    if case["valid"]:
        value = validator.validate(case["schema"], wire(case), case.get("binding"))
        assert isinstance(value, dict)
    else:
        with pytest.raises(ContractError) as caught:
            validator.validate(case["schema"], wire(case), case.get("binding"))
        assert caught.value.code == case["error"]


def test_idempotency_fingerprint_preserves_text_and_normalizes_only_json_representation():
    from devpilot_contracts import ContractValidator

    validator = ContractValidator(ROOT / "v1")
    original = b'{"project_id":"project-demo","message":"\\u4e2d\\u6587"}'
    reordered = '{"session_id":null,"message":"中文","project_id":"project-demo"}\r\n'.encode()
    # Literal independently specified canonical bytes; not produced by the function under test.
    canonical = '{"message":"中文","project_id":"project-demo","session_id":null}'.encode()
    expected = hashlib.sha256(canonical).hexdigest()
    assert validator.request_fingerprint(original) == expected
    assert validator.request_fingerprint(reordered) == expected
    lf = '{"message":"第一行\\n第二行","project_id":"project-demo"}'.encode()
    crlf = '{"message":"第一行\\r\\n第二行","project_id":"project-demo"}'.encode()
    assert validator.request_fingerprint(lf) != validator.request_fingerprint(crlf)


def test_every_schema_is_valid_and_registry_contains_only_local_resources():
    from devpilot_contracts import ContractValidator
    from jsonschema import Draft202012Validator

    validator = ContractValidator(ROOT / "v1")
    for file in (ROOT / "v1").glob("*.schema.json"):
        Draft202012Validator.check_schema(json.loads(file.read_text(encoding="utf-8")))
    assert (
        validator.validate("analysis-requested", wire(CASES[0]))["message_type"]
        == "analysis.requested.v1"
    )


def test_missing_schema_bundle_fails_before_accepting_traffic(tmp_path):
    from devpilot_contracts import ContractValidator

    with pytest.raises(ValueError, match="bundle"):
        ContractValidator(tmp_path)


def test_fingerprint_uses_raw_utf8_for_supplementary_unicode():
    from devpilot_contracts import ContractValidator

    raw = '{"project_id":"project-demo","message":"中文🔍"}'.encode()
    canonical = '{"message":"中文🔍","project_id":"project-demo","session_id":null}'.encode()
    assert (
        ContractValidator(ROOT / "v1").request_fingerprint(raw)
        == hashlib.sha256(canonical).hexdigest()
    )
