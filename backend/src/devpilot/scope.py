import hashlib
import json
import sqlite3
from uuid import uuid4

from agno.db.base import SessionType

from devpilot.contracts import TaskScope


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


class ScopeService:
    def __init__(self, db, projects):
        self.db = db
        self.projects = projects
        self.path = db.db_file
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS dp_scope (session_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, project_id TEXT NOT NULL)"
            )

    def bind(self, user_id, project_id, client_session_id=None):
        self.projects.get(project_id)
        TaskScope(user_id=user_id, project_id=project_id, session_id="", task_id="")
        session_id = client_session_id or str(uuid4())
        if not session_id.startswith("dp-"):
            # Preserve the P0 default-project namespace.
            parts = (
                [user_id, session_id]
                if project_id == "default"
                else [user_id, project_id, session_id]
            )
            session_id = "dp-" + digest(parts)
        existing = self.db.get_session(session_id, session_type=SessionType.WORKFLOW)
        if existing and existing.user_id != user_id:
            raise ValueError("Session belongs to another user")
        with sqlite3.connect(self.path, timeout=30) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT user_id, project_id FROM dp_scope WHERE session_id=?", (session_id,)
            ).fetchone()
            if row and row != (user_id, project_id):
                raise ValueError("Session scope mismatch")
            if not row and existing and project_id != "default":
                raise ValueError("Legacy session belongs to default project")
            conn.execute(
                "INSERT OR IGNORE INTO dp_scope VALUES (?, ?, ?)", (session_id, user_id, project_id)
            )
        return TaskScope(
            user_id=user_id, project_id=project_id, session_id=session_id, task_id=str(uuid4())
        )
