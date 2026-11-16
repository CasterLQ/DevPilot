"""Explicit local bootstrap using a private generated credential file."""

import hashlib
import json
import os
from pathlib import Path

import pymysql


def main():
    values = json.loads(Path("/run/devpilot/credentials.json").read_text())
    with pymysql.connect(
        host="mysql",
        user="devpilot_control",
        password=values["control"],
        database="devpilot_control",
        charset="utf8mb4",
        connect_timeout=5,
    ) as connection:
        with connection.cursor() as cursor:
            tenant = os.getenv("DEVPILOT_BOOTSTRAP_TENANT", "local")
            user = os.getenv("DEVPILOT_BOOTSTRAP_USER", "operator")
            project = os.getenv("DEVPILOT_BOOTSTRAP_PROJECT", "devpilot")
            cursor.execute("INSERT IGNORE INTO tenant(tenant_id) VALUES (%s)", (tenant,))
            cursor.execute(
                "INSERT IGNORE INTO app_user(tenant_id,user_id) VALUES (%s,%s)", (tenant, user)
            )
            cursor.execute(
                "INSERT IGNORE INTO project(tenant_id,project_id) VALUES (%s,%s)", (tenant, project)
            )
            cursor.execute(
                "INSERT IGNORE INTO project_membership(tenant_id,project_id,user_id,role) VALUES (%s,%s,%s,'ADMIN')",
                (tenant, project, user),
            )
            cursor.execute(
                "INSERT IGNORE INTO access_credential(credential_id,tenant_id,user_id,token_hash) VALUES (%s,%s,%s,%s)",
                (
                    "bootstrap-local",
                    tenant,
                    user,
                    hashlib.sha256(values["access_token"].encode()).hexdigest(),
                ),
            )
        connection.commit()
    print("Bootstrap identity and project provisioned")


if __name__ == "__main__":
    main()
