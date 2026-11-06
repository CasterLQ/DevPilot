"""Local-only identity administration; never expose this as an HTTP management API."""

import argparse
import sys
from pathlib import Path

from devpilot.auth.contracts import AuthenticationError
from devpilot.auth.service import AuthService
from devpilot.config import ROOT


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m devpilot.cli")
    parser.add_argument("--db", type=Path, default=ROOT / "data/devpilot.db")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("user_id")
    active = sub.add_parser("set-active")
    active.add_argument("user_id")
    active.add_argument("active", choices=["true", "false"])
    issue = sub.add_parser("issue-token")
    issue.add_argument("user_id")
    issue.add_argument("--ttl-seconds", type=int, default=86400)
    revoke = sub.add_parser("revoke-token")
    revoke.add_argument("credential_id")
    roles = sub.add_parser("set-roles")
    roles.add_argument("user_id")
    roles.add_argument("project_id")
    roles.add_argument("roles", nargs="*", choices=["viewer", "developer", "approver"])
    args = parser.parse_args(argv)
    auth = AuthService(args.db)
    try:
        if args.command == "create-user":
            auth.create_user(args.user_id)
        elif args.command == "set-active":
            auth.set_active(args.user_id, args.active == "true")
        elif args.command == "issue-token":
            # This is the sole intentional raw-credential output, once to the local operator.
            token = auth.issue_token(args.user_id, args.ttl_seconds)
            print(token)
            print("credential_id=" + auth.authenticate(token).credential_id, file=sys.stderr)
        elif args.command == "revoke-token":
            auth.revoke_token(args.credential_id)
        elif args.command == "set-roles":
            auth.set_roles(args.user_id, args.project_id, args.roles)
    except (ValueError, AuthenticationError) as exc:
        # Service exceptions have safe generic text; never include parsed command data.
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
