"""Pooled engine database connections (SQLAlchemy QueuePool + PyMySQL) and serialized schema migration."""

from __future__ import annotations

import os
from pathlib import Path
from threading import RLock
from typing import Any

import pymysql
from sqlalchemy.pool import QueuePool

_pool_lock = RLock()
_pools: dict[tuple[str, int, str, str, str], QueuePool] = {}


def _pool_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _pool_float(name: str, default: float, minimum: float = 0.5) -> float:
    try:
        return max(minimum, float(os.getenv(name, str(default))))
    except ValueError:
        return default


def _raw_connect(host: str, port: int, user: str, password: str, db_name: str):
    return pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=db_name,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=3,
        read_timeout=5,
        write_timeout=5,
    )


def _get_pool(db_name: str = "devpilot_engine") -> QueuePool:
    host = os.environ["DEVPILOT_DB_HOST"]
    port = int(os.getenv("DEVPILOT_DB_PORT", "3306"))
    user = os.environ["DEVPILOT_DB_USER"]
    password = os.environ["DEVPILOT_DB_PASSWORD"]
    key = (host, port, user, password, db_name)
    pool = _pools.get(key)
    if pool is not None:
        return pool
    with _pool_lock:
        pool = _pools.get(key)
        if pool is None:
            pool = QueuePool(
                creator=lambda: _raw_connect(host, port, user, password, db_name),
                pool_size=_pool_int("DEVPILOT_DB_POOL_SIZE", 4),
                max_overflow=_pool_int("DEVPILOT_DB_MAX_OVERFLOW", 4, minimum=0),
                timeout=_pool_float("DEVPILOT_DB_POOL_TIMEOUT", 5.0),
                recycle=_pool_int("DEVPILOT_DB_POOL_RECYCLE", 300, minimum=30),
                reset_on_return="rollback",
            )
            _pools[key] = pool
        return pool


class _PooledConnection:
    """Context-manager proxy returning PyMySQL connections cleanly to SQLAlchemy QueuePool."""

    def __init__(self, fairy: Any) -> None:
        self._fairy = fairy
        self._closed = False

    def cursor(self, *args, **kwargs):
        return self._fairy.cursor(*args, **kwargs)

    def commit(self) -> None:
        self._fairy.commit()

    def rollback(self) -> None:
        self._fairy.rollback()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._fairy.close()

    def __enter__(self) -> _PooledConnection:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        try:
            if exc_type is not None:
                try:
                    self._fairy.rollback()
                except Exception:
                    pass
        finally:
            self.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._fairy, name)


def _checkout_healthy(pool: QueuePool) -> _PooledConnection:
    fairy = pool.connect()
    try:
        ping = getattr(fairy, "ping", None)
        if callable(ping):
            ping(reconnect=True)
        return _PooledConnection(fairy)
    except Exception:
        try:
            fairy.invalidate()
        except Exception:
            pass
        try:
            fairy.close()
        except Exception:
            pass
        return _PooledConnection(pool.connect())


def database():
    return _checkout_healthy(_get_pool("devpilot_engine"))


def reset_database_pool() -> None:
    """Dispose all pooled connections (primarily for tests and graceful shutdown)."""
    with _pool_lock:
        for pool in _pools.values():
            try:
                pool.dispose()
            except Exception:
                pass
        _pools.clear()


def database_pool_stats() -> dict[str, int]:
    """Return aggregate pool metrics across initialized engine DB pools."""
    with _pool_lock:
        return {
            "pools": len(_pools),
            "size": sum(p.size() for p in _pools.values()),
            "checkedin": sum(p.checkedin() for p in _pools.values()),
            "checkedout": sum(p.checkedout() for p in _pools.values()),
            "overflow": sum(max(0, p.overflow()) for p in _pools.values()),
        }


def migrate():
    with database() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK('devpilot_engine_schema', 10) AS acquired")
        if cursor.fetchone()["acquired"] != 1:
            raise RuntimeError("Migration lock unavailable")
        try:
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS engine_schema_version(version INT PRIMARY KEY)"
            )
            for path in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
                version = int(path.name[:4])
                cursor.execute(
                    "SELECT version FROM engine_schema_version WHERE version=%s", (version,)
                )
                if cursor.fetchone():
                    continue
                for statement in path.read_text().split(";"):
                    if statement.strip():
                        cursor.execute(statement)
            connection.commit()
        finally:
            cursor.execute("SELECT RELEASE_LOCK('devpilot_engine_schema')")
