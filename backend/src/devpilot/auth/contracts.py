from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    user_id: str
    credential_id: str


class AuthenticationError(Exception):
    status_code = 401

    def __init__(self):
        super().__init__("Authentication required")


class AuthorizationError(Exception):
    def __init__(self, status_code: int = 403):
        self.status_code = status_code
        super().__init__("Not found" if status_code == 404 else "Forbidden")


# HTTP identity is inherited by child tasks without entering model/session data.
current_principal: ContextVar[Principal | None] = ContextVar("devpilot_principal", default=None)
