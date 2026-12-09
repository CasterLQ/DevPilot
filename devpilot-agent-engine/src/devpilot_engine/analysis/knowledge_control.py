"""Local process-safe index exclusion and atomic readiness records."""

import json
from pathlib import Path
from uuid import uuid4

from filelock import FileLock


class KnowledgeUnavailable(RuntimeError):
    pass


def knowledge_lock(vectors):
    vectors = Path(vectors).resolve()
    vectors.mkdir(parents=True, exist_ok=True)
    return FileLock(
        vectors / ".knowledge.lock", timeout=0, is_singleton=True, fallback_to_soft=False
    )


def read_index_state(vectors):
    try:
        value = json.loads((Path(vectors) / ".index-state.json").read_text(encoding="utf-8"))
        if isinstance(value, dict) and value.get("status") in {
            "stale",
            "indexing",
            "ready",
            "failed",
        }:
            return value
    except FileNotFoundError:
        return {"status": "untracked"}
    except (OSError, ValueError):
        pass
    return {"status": "failed", "error_code": "invalid_index_state"}


def write_index_state(vectors, state):
    path = Path(vectors) / ".index-state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + str(uuid4()) + ".tmp")
    try:
        temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def mark_index_stale(vectors):
    state = read_index_state(vectors)
    if state["status"] != "failed":
        write_index_state(vectors, {**state, "status": "stale"})
