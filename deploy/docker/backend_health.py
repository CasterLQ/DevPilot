"""Local container health: application responds and configured storage is writable."""
import os
import tempfile
import urllib.request
from pathlib import Path

with urllib.request.urlopen("http://127.0.0.1:7777/health", timeout=3) as response:
    if response.status != 200:
        raise SystemExit(1)
for name in ("WORKSPACE_ROOT", "KNOWLEDGE_DIR", "VECTOR_DIR", "FASTEMBED_CACHE_PATH"):
    with tempfile.TemporaryFile(dir=Path(os.environ[name])):
        pass
