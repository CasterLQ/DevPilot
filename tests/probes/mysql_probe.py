"""Probe-only factory and independent reader for the locked Agno MySQL adapter."""

import json
import os
import re
import sys

from agno.db.base import SessionType
from agno.db.mysql import MySQLDb
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


def make_database(url, prefix):
    if not re.fullmatch(r"[a-z0-9_]{1,24}", prefix):
        raise ValueError("Invalid probe table prefix")
    parsed = make_url(url)
    return MySQLDb(
        db_engine=create_engine(parsed),
        db_schema=parsed.database,
        create_schema=False,
        session_table=prefix + "_sessions",
        runs_table=prefix + "_runs",
        memory_table=prefix + "_memories",
        versions_table=prefix + "_versions",
    )


def read_probe(prefix):
    db = make_database(os.environ["M0_ENGINE_DB_URL"], prefix)
    session = db.get_session(
        "session-" + prefix, session_type=SessionType.WORKFLOW, user_id="tenant-a:user-a"
    )
    memories = db.get_user_memories(user_id="tenant-a:user-a")
    value = {
        "reader_pid": os.getpid(),
        "goal": session.session_data["session_state"]["goal"],
        "run_content": session.runs[0].content,
        "memory": json.loads(memories[0].memory),
    }
    db.close()
    return value


if __name__ == "__main__":
    print(json.dumps(read_probe(sys.argv[1]), ensure_ascii=False))
