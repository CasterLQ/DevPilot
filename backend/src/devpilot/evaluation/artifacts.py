import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def code_hashes():
    from devpilot.config import ROOT

    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((ROOT / "src/devpilot").rglob("*.py"))
    }


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + str(uuid4()) + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(encoded(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def seal(path, value):
    """Exclusive final artifacts. Mutable progress uses atomic_json separately."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = encoded(value)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    with path.with_suffix(path.suffix + ".sha256").open("x", encoding="ascii") as stream:
        stream.write(hashlib.sha256(raw).hexdigest() + "\n")


def verify(path):
    path = Path(path)
    raw = path.read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != path.with_suffix(path.suffix + ".sha256").read_text().strip()
    ):
        raise ValueError("Artifact hash mismatch: " + path.name)
    return json.loads(raw)


def read_journal(path):
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            # Killed during the last append: earlier fsynced attempts remain counted.
            rows.append({"kind": "journal_truncated"})
    return rows
