"""Engine database connection and serialized schema migration."""

import os
from pathlib import Path

import pymysql


def database():
    return pymysql.connect(
        host=os.environ["DEVPILOT_DB_HOST"],
        port=int(os.getenv("DEVPILOT_DB_PORT", "3306")),
        user=os.environ["DEVPILOT_DB_USER"],
        password=os.environ["DEVPILOT_DB_PASSWORD"],
        database="devpilot_engine",
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=3,
        read_timeout=5,
        write_timeout=5,
    )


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
