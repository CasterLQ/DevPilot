"""Verify saved live HTTP/SSE results and fresh SQLite reads without exposing credentials."""

import json

from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb

from devpilot.config import ARTIFACTS_DIR, Settings

settings = Settings()
result = json.loads((ARTIFACTS_DIR / "deepseek-http-demo.json").read_text(encoding="utf-8"))
stream = json.loads((ARTIFACTS_DIR / "deepseek-http-demo.stream.json").read_text(encoding="utf-8"))
db = SqliteDb(db_file=str(settings.db_file))
session = db.get_session(
    result["session_id"], session_type=SessionType.WORKFLOW, user_id="http-demo"
)
assert session and len(session.runs) == 2
assert all(getattr(run.status, "value", run.status) == "COMPLETED" for run in session.runs)
assert (
    db.get_session(result["session_id"], session_type=SessionType.WORKFLOW, user_id="other-user")
    is None
)
assert result["content"]["mode"] == stream["content"]["mode"] == "deepseek"

key = settings.model_api_key.get_secret_value()
redactions = 0
for path in [*ARTIFACTS_DIR.glob("deepseek-*.log"), *ARTIFACTS_DIR.glob("deepseek-*.json")]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if key and key in text:
        path.write_text(text.replace(key, "[REDACTED]"), encoding="utf-8")
        redactions += 1

report = result["content"]
print(
    json.dumps(
        {
            "model": settings.model_id,
            "status": result["status"],
            "run_id": result["run_id"],
            "session_id": result["session_id"],
            "issue_titles": [issue["title"] for issue in report["issues"]],
            "sources": [doc["source"] for doc in report["documents"]],
            "tools": report["tools"],
            "trace": report["trace"],
            "stream_event": stream["event"],
            "stored_runs": len(session.runs),
            "other_user_denied": True,
            "repository_mode": report["repository_mode"],
            "secret_redactions_needed": redactions,
        },
        ensure_ascii=False,
        indent=2,
    )
)
