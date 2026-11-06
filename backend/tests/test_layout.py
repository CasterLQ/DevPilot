"""Runtime paths and subprocess imports survive the backend relocation."""

import json
import subprocess
import sys

import pytest

from devpilot.config import ARTIFACTS_DIR, PROJECT_ROOT, ROOT


@pytest.mark.parametrize("location", ["project", "backend", "unrelated"])
def test_runtime_paths_and_imports_are_independent_of_working_directory(tmp_path, location):
    cwd = {"project": PROJECT_ROOT, "backend": ROOT, "unrelated": tmp_path}[location]
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from devpilot.config import ROOT,Settings; "
            "from devpilot.main import create_app; "
            "from devpilot.mcp_server import main; "
            "s=Settings(_env_file=None,model_provider='mock',database_url='sqlite:///data/probe.db',"
            "workspace_root='data/workspace',knowledge_dir='data/knowledge',vector_dir='data/vectors'); "
            "print(json.dumps([str(s.db_file),str(s.workspace_root),str(s.knowledge_dir),"
            "str(s.vector_dir),str(Settings.model_config['env_file'])]))",
        ],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert json.loads(result.stdout) == [
        str(ROOT / "data/probe.db"),
        str(ROOT / "data/workspace"),
        str(ROOT / "data/knowledge"),
        str(ROOT / "data/vectors"),
        str(ROOT / ".env"),
    ]
    assert (ROOT / "docs/LONG_TERM_GOALS_AND_ACCEPTANCE.md").is_file()
    assert ARTIFACTS_DIR == PROJECT_ROOT / "artifacts"
