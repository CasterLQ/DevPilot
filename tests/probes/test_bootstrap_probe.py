import json
import subprocess
import sys
from pathlib import Path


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
