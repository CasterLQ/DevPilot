import hashlib
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable
from uuid import uuid4

from devpilot.auth.contracts import AuthenticationError, Principal

ROLES = frozenset({"viewer", "developer", "approver"})


class AuthService:
    def __init__(self, path: Path, clock: Callable = time.time):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS dp_auth_users (
                    user_id TEXT PRIMARY KEY, active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS dp_auth_credentials (
                    credential_id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
                    token_digest TEXT NOT NULL UNIQUE, expires_at REAL NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS dp_auth_roles (
                    user_id TEXT NOT NULL, project_id TEXT NOT NULL, role TEXT NOT NULL,
                    PRIMARY KEY(user_id, project_id, role));
                CREATE TABLE IF NOT EXISTS dp_auth_versions (
                    project_id TEXT PRIMARY KEY, version INTEGER NOT NULL);
            """)

    @contextmanager
    def connect(self, conn=None):
        if conn is not None:
            yield conn
            return
        owned = sqlite3.connect(self.path, timeout=30)
        try:
            with owned:
                yield owned
        finally:
            owned.close()

    @staticmethod
    def _id(value):
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            raise ValueError("Invalid identity or project")

    @staticmethod
    def _bump(conn, project_id):
        conn.execute(
            """INSERT INTO dp_auth_versions VALUES (?,1)
            ON CONFLICT(project_id) DO UPDATE SET version=version+1""",
            (project_id,),
        )

    def create_user(self, user_id: str) -> None:
        self._id(user_id)
        with self.connect() as conn:
            conn.execute("INSERT OR IGNORE INTO dp_auth_users(user_id) VALUES (?)", (user_id,))

    def set_active(self, user_id: str, active: bool) -> None:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if (
                conn.execute(
                    "UPDATE dp_auth_users SET active=? WHERE user_id=?", (int(active), user_id)
                ).rowcount
                != 1
            ):
                raise ValueError("Unknown user")
            for row in conn.execute(
                "SELECT DISTINCT project_id FROM dp_auth_roles WHERE user_id=?", (user_id,)
            ).fetchall():
                self._bump(conn, row[0])

    def issue_token(self, user_id: str, ttl_seconds: int = 86400) -> str:
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or ttl_seconds <= 0:
            raise ValueError("TTL must be positive seconds")
        token = secrets.token_urlsafe(48)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT active FROM dp_auth_users WHERE user_id=?", (user_id,)
            ).fetchone()
            if row is None or not row[0]:
                raise AuthenticationError()
            conn.execute(
                "INSERT INTO dp_auth_credentials VALUES (?,?,?,?,0)",
                (
                    str(uuid4()),
                    user_id,
                    hashlib.sha256(token.encode()).hexdigest(),
                    self.clock() + ttl_seconds,
                ),
            )
        return token

    def revoke_token(self, credential_id: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE dp_auth_credentials SET revoked=1 WHERE credential_id=?", (credential_id,)
            )

    def set_roles(self, user_id: str, project_id: str, roles: list[str]) -> None:
        self._id(project_id)
        if any(role not in ROLES for role in roles):
            raise ValueError("Unknown role")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if (
                conn.execute("SELECT 1 FROM dp_auth_users WHERE user_id=?", (user_id,)).fetchone()
                is None
            ):
                raise ValueError("Unknown user")
            conn.execute(
                "DELETE FROM dp_auth_roles WHERE user_id=? AND project_id=?", (user_id, project_id)
            )
            conn.executemany(
                "INSERT INTO dp_auth_roles VALUES (?,?,?)",
                [(user_id, project_id, role) for role in set(roles)],
            )
            self._bump(conn, project_id)

    def authenticate(self, bearer: str) -> Principal:
        if not isinstance(bearer, str) or not bearer or len(bearer) > 1024:
            raise AuthenticationError()
        digest = hashlib.sha256(bearer.encode()).hexdigest()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT user_id,credential_id FROM dp_auth_credentials WHERE token_digest=?",
                (digest,),
            ).fetchone()
            if row is None:
                raise AuthenticationError()
            principal = Principal(row[0], row[1])
            self.validate_principal(principal, conn=conn)
            return principal

    def validate_principal(self, principal: Principal, conn=None) -> None:
        if not isinstance(principal, Principal):
            raise AuthenticationError()
        with self.connect(conn) as current:
            row = current.execute(
                """SELECT u.active,c.revoked,c.expires_at
                FROM dp_auth_credentials c JOIN dp_auth_users u ON u.user_id=c.user_id
                WHERE c.credential_id=? AND c.user_id=?""",
                (principal.credential_id, principal.user_id),
            ).fetchone()
            if row is None or not row[0] or row[1] or row[2] <= self.clock():
                raise AuthenticationError()

    def authorization_version(self, project_id: str, conn=None) -> int:
        with self.connect(conn) as current:
            row = current.execute(
                "SELECT version FROM dp_auth_versions WHERE project_id=?", (project_id,)
            ).fetchone()
            return row[0] if row else 0
