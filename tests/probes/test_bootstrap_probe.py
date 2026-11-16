import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest


def test_bootstrap_is_repeatable_and_does_not_rotate_existing_credentials(tmp_path):
    source = Path(__file__).parent / "infra" / "bootstrap.py"
    target = tmp_path / "bootstrap.py"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    subprocess.run([sys.executable, str(target)], check=True, capture_output=True)
    original = json.loads((tmp_path / "runtime" / "connection.json").read_text())
    result = subprocess.run([sys.executable, str(target)], capture_output=True)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert json.loads((tmp_path / "runtime" / "connection.json").read_text()) == original
    (tmp_path / "runtime" / "init.sql").chmod(0o600)


@pytest.mark.skipif(os.name == "nt", reason="Unix directory permissions are verified on Linux")
def test_preexisting_runtime_is_made_private_before_writing_credentials(tmp_path):
    source = Path(__file__).parent / "infra" / "bootstrap.py"
    target = tmp_path / "bootstrap.py"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    runtime.chmod(0o755)
    subprocess.run([sys.executable, str(target)], check=True, capture_output=True)
    assert stat.S_IMODE(runtime.stat().st_mode) == 0o700
    assert stat.S_IMODE((runtime / "connection.json").stat().st_mode) == 0o600
    assert stat.S_IMODE((runtime / "init.sql").stat().st_mode) == 0o444
