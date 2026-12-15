import hashlib
import hmac
import os
import secrets
from contextlib import asynccontextmanager

import pika
import pymysql
import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response

from devpilot_engine.analysis.tracing import (
    bind_traceparent,
    format_traceparent,
    parse_traceparent,
)
from devpilot_engine.knowledge_limits import MAX_UPLOAD_REQUEST_BYTES
from devpilot_engine.storage.database import database as execution_database
from devpilot_engine.storage.database import migrate


def database():
    return pymysql.connect(
        host=os.environ["DEVPILOT_DB_HOST"],
        port=int(os.getenv("DEVPILOT_DB_PORT", "3306")),
        user=os.environ["DEVPILOT_DB_USER"],
        password=os.environ["DEVPILOT_DB_PASSWORD"],
        database="devpilot_engine",
        charset="utf8mb4",
        connect_timeout=3,
        read_timeout=3,
        write_timeout=3,
    )


@asynccontextmanager
async def lifespan(app):
    if len(os.environ["DEVPILOT_INTERNAL_TOKEN_SHA256"]) != 64:
        raise RuntimeError("Invalid service identity configuration")
    with database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS engine_schema_version (version INT PRIMARY KEY)"
            )
            cursor.execute("INSERT IGNORE INTO engine_schema_version VALUES (1)")
        connection.commit()
    migrate()
    yield


app = FastAPI(
    title="DevPilot Agent Engine",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.middleware("http")
async def traceparent_middleware(request: Request, call_next):
    inbound = request.headers.get("traceparent")
    parsed = parse_traceparent(inbound)
    if parsed is not None:
        trace_id, parent_span_id, flags = parsed
        active_header = format_traceparent(trace_id, parent_span_id, flags)
    else:
        trace_id = secrets.token_hex(16)
        parent_span_id = secrets.token_hex(8)
        flags = "01"
        active_header = format_traceparent(trace_id, parent_span_id, flags)
    request.state.trace_id = trace_id
    request.state.parent_span_id = parent_span_id
    with bind_traceparent(active_header):
        response = await call_next(request)
    response.headers["traceparent"] = format_traceparent(trace_id, parent_span_id, flags)
    return response


@app.post("/internal/v1/resources/{operation}")
async def resources(
    operation: str, request: Request, authorization: str = Header(default="")
):
    from starlette.concurrency import run_in_threadpool

    from devpilot_engine.api.resources import dispatch

    identity(authorization)
    limit = MAX_UPLOAD_REQUEST_BYTES if operation == "job" else 262144
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > limit:
            raise HTTPException(413, "TOO_LARGE")
    return await run_in_threadpool(dispatch, operation, bytes(raw))


@app.get("/health/live")
def live():
    return {"status": "UP"}


@app.get("/health/ready")
def ready():
    try:
        with database() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT version FROM engine_schema_version WHERE version=1")
            if cursor.fetchone() != (1,):
                raise RuntimeError("Migration missing")
        with redis.Redis(
            host=os.environ["DEVPILOT_REDIS_HOST"],
            port=int(os.getenv("DEVPILOT_REDIS_PORT", "6379")),
            password=os.environ["DEVPILOT_REDIS_PASSWORD"],
            socket_timeout=3,
            socket_connect_timeout=3,
        ) as client:
            client.ping()
        connection = pika.BlockingConnection(
            pika.ConnectionParameters(
                host=os.environ["DEVPILOT_RABBIT_HOST"],
                port=int(os.getenv("DEVPILOT_RABBIT_PORT", "5672")),
                virtual_host="devpilot",
                credentials=pika.PlainCredentials(
                    os.environ["DEVPILOT_RABBIT_USER"],
                    os.environ["DEVPILOT_RABBIT_PASSWORD"],
                ),
                connection_attempts=1,
                socket_timeout=3,
                stack_timeout=5,
                blocked_connection_timeout=3,
            )
        )
        connection.close()
        from devpilot_engine.analysis.milvus_store import get_milvus_store, vector_backend

        if vector_backend() == "milvus":
            get_milvus_store().health_check()
    except Exception:
        raise HTTPException(503, detail="DEPENDENCY_UNAVAILABLE") from None
    return {"status": "UP", "schema_version": 1, "vector_backend": vector_backend()}


@app.get("/internal/v1/identity")
def identity(authorization: str = Header(default="")):
    scheme, _, token = authorization.partition(" ")
    digest = hashlib.sha256(token.encode()).hexdigest()
    if scheme != "Bearer" or not hmac.compare_digest(
        digest, os.environ["DEVPILOT_INTERNAL_TOKEN_SHA256"]
    ):
        raise HTTPException(401, detail="UNAUTHENTICATED")
    return {"service": "devpilot-agent-engine", "version": "0.1.0"}


def service_auth(authorization: str = Header(default="")):
    identity(authorization)


def scope(execution_id, tenant_id, project_id, task_id, generation):
    with execution_database() as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT execution_id FROM execution_job WHERE execution_id=%s AND tenant_id=%s
            AND project_id=%s AND task_id=%s AND generation=%s""",
            (execution_id, tenant_id, project_id, task_id, generation),
        )
        if cursor.fetchone() is None:
            raise HTTPException(404, detail="NOT_FOUND")


@app.get("/internal/v1/artifacts/{artifact_id}", dependencies=[Depends(service_auth)])
def artifact(
    artifact_id: str,
    execution_id: str,
    tenant_id: str,
    project_id: str,
    task_id: str,
    generation: int,
):
    scope(execution_id, tenant_id, project_id, task_id, generation)
    with execution_database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT body FROM engine_artifact WHERE artifact_id=%s AND execution_id=%s",
            (artifact_id, execution_id),
        )
        row = cursor.fetchone()
        if row is None:
            raise HTTPException(404, detail="NOT_FOUND")
        return Response(row["body"], media_type="application/json")


@app.get(
    "/internal/v1/executions/{execution_id}/lease", dependencies=[Depends(service_auth)]
)
def execution_lease(
    execution_id: str, tenant_id: str, project_id: str, task_id: str, generation: int
):
    scope(execution_id, tenant_id, project_id, task_id, generation)
    with execution_database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT state='RUNNING' AND lease_until>CURRENT_TIMESTAMP(6) AS active,worker_id,lease_epoch FROM execution_job WHERE execution_id=%s",
            (execution_id,),
        )
        row = cursor.fetchone()
    return {
        "active": bool(row["active"]),
        "worker_id": row["worker_id"],
        "lease_epoch": row["lease_epoch"],
    }


@app.get(
    "/internal/v1/executions/{execution_id}/events",
    dependencies=[Depends(service_auth)],
)
def events(
    execution_id: str,
    tenant_id: str,
    project_id: str,
    task_id: str,
    generation: int,
    after_sequence: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
):
    scope(execution_id, tenant_id, project_id, task_id, generation)
    with execution_database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT wire FROM engine_event WHERE execution_id=%s AND sequence>%s ORDER BY sequence LIMIT %s",
            (execution_id, after_sequence, limit),
        )
        import json

        return [json.loads(row["wire"]) for row in cursor.fetchall()]
