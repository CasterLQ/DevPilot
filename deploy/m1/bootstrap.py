"""Generate private first-boot configuration. Existing credentials survive reruns."""

import hashlib
import json
import os
import secrets
from pathlib import Path


def main():
    runtime = Path(__file__).resolve().parent / "runtime"
    runtime.mkdir(mode=0o700, exist_ok=True)
    runtime.chmod(0o700)
    os.umask(0o077)
    path = runtime / "credentials.json"
    keys = [
        "root",
        "migrator",
        "control",
        "engine",
        "rabbit_control",
        "rabbit_engine",
        "redis",
        "access_token",
        "internal_token",
    ]
    values = (
        json.loads(path.read_text())
        if path.exists()
        else {key: secrets.token_hex(32) for key in keys}
    )
    values.setdefault("engine_control_token", secrets.token_hex(32))
    for name in ["redis.conf", "rabbitmq.conf", "definitions.json"]:
        if (runtime / name).exists():
            (runtime / name).chmod(0o600)
    path.write_text(json.dumps(values), encoding="utf-8")
    (runtime / "mysql_root_password").write_text(values["root"])
    sql = [
        "CREATE DATABASE devpilot_control CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;",
        "CREATE DATABASE devpilot_engine CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;",
    ]
    for user, key, grants, database in [
        ("devpilot_migrator", "migrator", "ALL", "devpilot_control"),
        ("devpilot_control", "control", "SELECT,INSERT,UPDATE,DELETE", "devpilot_control"),
        ("devpilot_engine", "engine", "ALL", "devpilot_engine"),
    ]:
        sql += [
            f"CREATE USER '{user}'@'%' IDENTIFIED BY '{values[key]}';",
            f"GRANT {grants} ON {database}.* TO '{user}'@'%';",
        ]
    init = runtime / "init.sql"
    if init.exists():
        init.chmod(0o600)
    init.write_text("\n".join(sql) + "\n")
    init.chmod(0o444)  # Container mysql UID reads it through a private host directory.
    (runtime / "redis.conf").write_text(
        f"bind 0.0.0.0\nprotected-mode yes\nrequirepass {values['redis']}\nappendonly yes\nmaxmemory 64mb\nmaxmemory-policy noeviction\n"
    )
    (runtime / "redis.conf").chmod(0o444)
    (runtime / "rabbitmq.conf").write_text(
        "definitions.import_backend = local_filesystem\ndefinitions.local.path = /etc/rabbitmq/definitions.json\nloopback_users.guest = true\n"
    )
    (runtime / "rabbitmq.conf").chmod(0o444)
    definitions = {
        "vhosts": [{"name": "devpilot"}],
        "users": [],
        "permissions": [],
        "exchanges": [],
        "queues": [],
        "bindings": [],
    }
    for name in [
        "devpilot.commands",
        "devpilot.events",
        "devpilot.dead",
        "devpilot.retry",
        "devpilot.result-retry",
    ]:
        definitions["exchanges"].append(
            {
                "name": name,
                "vhost": "devpilot",
                "type": "topic",
                "durable": True,
                "auto_delete": False,
                "internal": False,
                "arguments": {},
            }
        )
    for name, source, key in [
        ("devpilot.analysis.v1", "devpilot.commands", "analysis.requested.v1"),
        ("devpilot.execution-control.v1", "devpilot.commands", "execution.cancel.requested.v1"),
        ("devpilot.execution-events.v1", "devpilot.events", "execution.#"),
        ("devpilot.dlq.v1", "devpilot.dead", "#"),
        ("devpilot.analysis.retry.v1", "devpilot.retry", "analysis.requested.v1"),
        ("devpilot.execution-control.retry.v1", "devpilot.retry", "execution.cancel.requested.v1"),
        ("devpilot.execution-events.retry.v1", "devpilot.result-retry", "#"),
    ]:
        arguments = {} if name == "devpilot.dlq.v1" else {"x-dead-letter-exchange": "devpilot.dead"}
        if name == "devpilot.analysis.retry.v1":
            arguments = {
                "x-message-ttl": 10000,
                "x-dead-letter-exchange": "devpilot.commands",
                "x-dead-letter-routing-key": "analysis.requested.v1",
            }
        elif name == "devpilot.execution-control.retry.v1":
            arguments = {
                "x-message-ttl": 10000,
                "x-dead-letter-exchange": "devpilot.commands",
                "x-dead-letter-routing-key": "execution.cancel.requested.v1",
            }
        elif name == "devpilot.execution-events.retry.v1":
            arguments = {"x-message-ttl": 10000, "x-dead-letter-exchange": "devpilot.events"}
        definitions["queues"].append(
            {
                "name": name,
                "vhost": "devpilot",
                "durable": True,
                "auto_delete": False,
                "arguments": arguments,
            }
        )
        if source:
            definitions["bindings"].append(
                {
                    "source": source,
                    "vhost": "devpilot",
                    "destination": name,
                    "destination_type": "queue",
                    "routing_key": key,
                    "arguments": {},
                }
            )
    for user, key, write, read in [
        (
            "devpilot_control",
            "rabbit_control",
            "^devpilot\\.(commands|dead|result-retry)$",
            "^devpilot\\.execution-events\\.v1$",
        ),
        (
            "devpilot_engine",
            "rabbit_engine",
            "^devpilot\\.(events|dead|retry)$",
            "^devpilot\\.(analysis|execution-control)\\.v1$",
        ),
    ]:
        salt = secrets.token_bytes(4)
        import base64

        password_hash = base64.b64encode(
            salt + hashlib.sha256(salt + values[key].encode()).digest()
        ).decode()
        definitions["users"].append(
            {
                "name": user,
                "password_hash": password_hash,
                "hashing_algorithm": "rabbit_password_hashing_sha256",
                "tags": [],
            }
        )
        definitions["permissions"].append(
            {"user": user, "vhost": "devpilot", "configure": "^$", "write": write, "read": read}
        )
    (runtime / "definitions.json").write_text(json.dumps(definitions))
    (runtime / "definitions.json").chmod(0o444)
    common = {
        "DEVPILOT_REDIS_HOST": "redis",
        "DEVPILOT_REDIS_PORT": "6379",
        "DEVPILOT_REDIS_PASSWORD": values["redis"],
        "DEVPILOT_RABBIT_HOST": "rabbitmq",
        "DEVPILOT_RABBIT_PORT": "5672",
    }
    control = common | {
        "DEVPILOT_DB_URL": "jdbc:mysql://mysql:3306/devpilot_control?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&allowPublicKeyRetrieval=true&useSSL=false",
        "DEVPILOT_DB_USER": "devpilot_control",
        "DEVPILOT_DB_PASSWORD": values["control"],
        "DEVPILOT_MIGRATION_USER": "devpilot_migrator",
        "DEVPILOT_MIGRATION_PASSWORD": values["migrator"],
        "DEVPILOT_RABBIT_USER": "devpilot_control",
        "DEVPILOT_RABBIT_PASSWORD": values["rabbit_control"],
        "DEVPILOT_ENGINE_URL": "http://agent-engine:8000",
        "DEVPILOT_ENGINE_TOKEN": values["internal_token"],
        "DEVPILOT_ENGINE_SERVICE_TOKEN_SHA256": hashlib.sha256(
            values["engine_control_token"].encode()
        ).hexdigest(),
    }
    engine = common | {
        "DEVPILOT_DB_HOST": "mysql",
        "DEVPILOT_DB_USER": "devpilot_engine",
        "DEVPILOT_DB_PASSWORD": values["engine"],
        "DEVPILOT_RABBIT_USER": "devpilot_engine",
        "DEVPILOT_RABBIT_PASSWORD": values["rabbit_engine"],
        "DEVPILOT_CONTROL_URL": "http://control-plane:8080",
        "DEVPILOT_CONTROL_TOKEN": values["engine_control_token"],
        "DEVPILOT_EXECUTOR_MODE": "agno",
        "MODEL_PROVIDER": "mock",
        "DEVPILOT_DATA_ROOT": "/var/lib/devpilot",
        "FASTEMBED_CACHE_PATH": "/models",
        "OMP_NUM_THREADS": "1",
        "DEVPILOT_INTERNAL_TOKEN_SHA256": hashlib.sha256(
            values["internal_token"].encode()
        ).hexdigest(),
    }
    for name, config in [("control.env", control), ("engine.env", engine)]:
        (runtime / name).write_text("".join(f"{key}={value}\n" for key, value in config.items()))
    print("M1 private configuration prepared")


if __name__ == "__main__":
    main()
