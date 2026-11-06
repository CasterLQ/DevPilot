from devpilot.auth.contracts import AuthorizationError
from devpilot.auth.service import AuthService

PERMISSIONS = {
    "viewer": {"tasks.read", "memories.read", "knowledge.read", "mcp.read"},
    "developer": {
        "tasks.read",
        "tasks.run",
        "mcp.read",
        "mcp.check",
        "knowledge.read",
        "knowledge.write",
        "memories.read",
        "memories.write",
        "actions.propose",
        "actions.read",
        "approvals.read",
        "approvals.revoke",
        "tasks.resume",
        "tasks.reconcile",
        "tasks.cancel",
    },
    "approver": {
        "actions.read",
        "approvals.read",
        "approvals.decide",
        "approvals.revoke",
        "tasks.reconcile",
    },
}
PREVIEW_PERMISSIONS = {
    "actions.read",
    "approvals.read",
    "approvals.decide",
    "approvals.revoke",
    "tasks.reconcile",
}


class Policy:
    def __init__(self, auth: AuthService):
        self.auth = auth

    def authorize(self, principal, project_id, permission, owner_id=None, conn=None) -> None:
        with self.auth.connect(conn) as current:
            self.auth.validate_principal(principal, conn=current)
            roles = {
                row[0]
                for row in current.execute(
                    "SELECT role FROM dp_auth_roles WHERE user_id=? AND project_id=?",
                    (principal.user_id, project_id),
                )
            }
            if not roles:
                raise AuthorizationError(404)
            if owner_id is not None and owner_id != principal.user_id:
                if "approver" not in roles or permission not in PREVIEW_PERMISSIONS:
                    raise AuthorizationError(404)
            if not any(permission in PERMISSIONS.get(role, set()) for role in roles):
                raise AuthorizationError(403)
