import os
import sys
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))


@pytest.fixture
def mysql_urls():
    keys = ["M0_ENGINE_DB_URL", "M0_CONTROL_DB_URL"]
    missing = [key for key in keys if not os.environ.get(key)]
    if missing:
        pytest.fail("M0 requires real isolated MySQL connection variables: " + ", ".join(missing))
    return tuple(make_url(os.environ[key]) for key in keys)
