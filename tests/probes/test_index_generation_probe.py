"""Compatibility probes for immutable generations, not the production index publisher."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def run_reader(root: Path, generation: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("index_probe.py")), str(root), generation],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return json.loads(result.stdout.splitlines()[-1])


def test_failed_generation_does_not_replace_published_index(tmp_path):
    """A failed rebuild must not destroy the active generation, as old drop/create would."""
    from index_probe import GenerationProbe

    probe = GenerationProbe(tmp_path)
    old_docs = tmp_path / "old_docs"
    old_docs.mkdir()
    (old_docs / "policy.md").write_text("重试策略：失败最多重试一次。", encoding="utf-8")
    probe.build("g1", old_docs)
    probe.publish("g1")
    invalid_docs = tmp_path / "invalid_docs"
    invalid_docs.mkdir()
    (invalid_docs / "bad.md").write_bytes(b"\xff\xfe\xff")
    with pytest.raises(UnicodeError):
        probe.build("g2", invalid_docs)
    assert probe.active_generation() == "g1"
    assert run_reader(tmp_path, "g1")["documents"] == ["policy.md"]
    with pytest.raises(ValueError, match="not ready"):
        probe.publish("g2")


def test_old_generation_remains_readable_after_new_publish(tmp_path):
    from index_probe import GenerationProbe

    probe = GenerationProbe(tmp_path)
    for generation, name, body in [
        ("g1", "old.md", "事务规范：旧版任务使用 SQLite。"),
        ("g2", "new.md", "事务规范：新版任务使用 MySQL。"),
    ]:
        docs = tmp_path / (generation + "_docs")
        docs.mkdir()
        (docs / name).write_text(body, encoding="utf-8")
        probe.build(generation, docs)
        probe.publish(generation)
    assert probe.active_generation() == "g2"
    assert run_reader(tmp_path, "g1")["documents"] == ["old.md"]
    assert run_reader(tmp_path, "g2")["documents"] == ["new.md"]


def test_two_independent_readers_can_query_same_generation(tmp_path):
    from index_probe import GenerationProbe

    probe = GenerationProbe(tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "safety.md").write_text("审批要求：申请人与审批人必须不同。", encoding="utf-8")
    probe.build("g1", docs)
    command = [
        sys.executable,
        str(Path(__file__).with_name("index_probe.py")),
        str(tmp_path),
        "g1",
        "--barrier",
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    readers = [
        subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
        )
        for _ in range(2)
    ]
    results = [reader.communicate(timeout=90) for reader in readers]
    assert [reader.returncode for reader in readers] == [0, 0], results
    assert len(list((tmp_path / "readers-ready").iterdir())) == 2
    for stdout, _ in results:
        assert json.loads(stdout.splitlines()[-1])["documents"] == ["safety.md"]
