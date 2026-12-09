"""Create probe-only credentials on the VM; never print or commit generated values."""

import json
import os
import secrets
from pathlib import Path


def main():
    runtime = Path(__file__).resolve().parent / "runtime"
    runtime.mkdir(mode=0o700, exist_ok=True)
    runtime.chmod(0o700)
    credential_file = runtime / "connection.json"
    os.umask(0o077)
    credentials = (
        json.loads(credential_file.read_text(encoding="utf-8"))
        if credential_file.exists()
        else {key: secrets.token_hex(24) for key in ["root", "engine", "control", "rabbit"]}
    )
    credential_file.write_text(json.dumps(credentials), encoding="utf-8")
    (runtime / "mysql_root_password").write_text(credentials["root"], encoding="utf-8")
    sql = "\n".join(
        [
            "CREATE DATABASE IF NOT EXISTS devpilot_m0_control CHARACTER SET utf8mb4;",
            "CREATE DATABASE IF NOT EXISTS devpilot_m0_engine CHARACTER SET utf8mb4;",
            "CREATE USER IF NOT EXISTS 'devpilot_control'@'%' IDENTIFIED BY '"
            + credentials["control"]
            + "';",
            "CREATE USER IF NOT EXISTS 'devpilot_engine'@'%' IDENTIFIED BY '"
            + credentials["engine"]
            + "';",
            "GRANT ALL ON devpilot_m0_control.* TO 'devpilot_control'@'%';",
            "GRANT ALL ON devpilot_m0_engine.* TO 'devpilot_engine'@'%';",
        ]
    )
    if (runtime / "init.sql").exists():
        (runtime / "init.sql").chmod(0o600)
    (runtime / "init.sql").write_text(sql + "\n", encoding="utf-8")
    # Parent directory remains 0700 on host; the container's mysql UID must read this bind file.
    (runtime / "init.sql").chmod(0o444)
    (runtime / "rabbitmq.env").write_text(
        "RABBITMQ_DEFAULT_USER=devpilot_m0\nRABBITMQ_DEFAULT_VHOST=devpilot_m0\n"
        + "RABBITMQ_DEFAULT_PASS="
        + credentials["rabbit"]
        + "\n",
        encoding="utf-8",
    )
    print("M0 private credentials and init script prepared")


if __name__ == "__main__":
    main()
