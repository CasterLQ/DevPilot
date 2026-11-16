import hashlib
import hmac
import os
from contextlib import asynccontextmanager

import pika
import pymysql
import redis
from fastapi import FastAPI, Header, HTTPException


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
    yield


app = FastAPI(
    title="DevPilot Agent Engine",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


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
                    os.environ["DEVPILOT_RABBIT_USER"], os.environ["DEVPILOT_RABBIT_PASSWORD"]
                ),
                connection_attempts=1,
                socket_timeout=3,
                stack_timeout=5,
                blocked_connection_timeout=3,
            )
        )
        connection.close()
    except Exception:
        raise HTTPException(503, detail="DEPENDENCY_UNAVAILABLE") from None
    return {"status": "UP", "schema_version": 1}


@app.get("/internal/v1/identity")
def identity(authorization: str = Header(default="")):
    scheme, _, token = authorization.partition(" ")
    digest = hashlib.sha256(token.encode()).hexdigest()
    if scheme != "Bearer" or not hmac.compare_digest(
        digest, os.environ["DEVPILOT_INTERNAL_TOKEN_SHA256"]
    ):
        raise HTTPException(401, detail="UNAUTHENTICATED")
    return {"service": "devpilot-agent-engine", "version": "0.1.0"}
