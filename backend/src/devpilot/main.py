import json
from urllib.parse import parse_qsl, urlencode

from agno.os import AgentOS
from starlette.responses import JSONResponse

from devpilot.api import business_router
from devpilot.auth.contracts import AuthenticationError, AuthorizationError, current_principal
from devpilot.auth.policy import Policy
from devpilot.auth.service import AuthService
from devpilot.config import Settings
from devpilot.product_api import product_router
from devpilot.workflow import build_workflow


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    auth = AuthService(settings.db_file)
    policy = Policy(auth)
    workflow = build_workflow(settings)
    runtime = AgentOS(name=settings.app_name, workflows=[workflow], db=workflow.db, telemetry=False)
    app = runtime.get_app()
    app.state.auth_service = auth
    allowed = {
        "/health",
        "/config",
        "/workflows",
        "/workflows/{workflow_id}",
        "/workflows/{workflow_id}/runs",
    }

    @app.middleware("http")
    async def guard_surface(request, call_next):
        path = request.url.path
        public = request.method == "GET" and path in {
            "/health",
            "/config",
            "/workflows",
            "/openapi.json",
            "/docs",
            "/docs/oauth2-redirect",
            "/redoc",
        }
        execute = path == "/workflows/devpilot-analysis/runs" and request.method == "POST"
        if not (public or execute or path.startswith("/devpilot/")):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        if public:
            if path == "/config":
                return JSONResponse(
                    {
                        "name": settings.app_name,
                        "authentication_required": True,
                        "workflows": ["devpilot-analysis"],
                    }
                )
            if path == "/workflows":
                return JSONResponse([{"id": "devpilot-analysis", "name": "DevPilot Analysis"}])
            return await call_next(request)
        try:
            authorizations = request.headers.getlist("authorization")
            if len(authorizations) != 1:
                raise AuthenticationError()
            parts = authorizations[0].split()
            if len(parts) != 2 or parts[0].lower() != "bearer":
                raise AuthenticationError()
            principal = auth.authenticate(parts[1])
            denied = 404 if request.method in {"GET", "DELETE"} else 403
            if any(value != principal.user_id for value in request.query_params.getlist("user_id")):
                raise AuthorizationError(denied)
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if execute:
                if not content_type.startswith("application/x-www-form-urlencoded"):
                    return JSONResponse({"detail": "Use URL-encoded task form"}, status_code=415)
                try:
                    fields = parse_qsl(
                        (await request.body()).decode("utf-8"), keep_blank_values=True
                    )
                except UnicodeError:
                    return JSONResponse({"detail": "Invalid task form"}, status_code=400)
                if any(value != principal.user_id for key, value in fields if key == "user_id"):
                    raise AuthorizationError(403)
                if any(value != "default" for key, value in fields if key == "project_id"):
                    raise AuthorizationError(404)
                if any(value != "default" for value in request.query_params.getlist("project_id")):
                    raise AuthorizationError(404)
                policy.authorize(principal, "default", "tasks.run", owner_id=principal.user_id)
                fields = [
                    (key, value)
                    for key, value in fields
                    if key in {"message", "session_id", "stream"}
                ]
                fields.append(("user_id", principal.user_id))
                request._body = urlencode(fields).encode()
                request.scope["headers"] = [
                    (key, value)
                    for key, value in request.scope["headers"]
                    if key.lower() != b"content-length"
                ] + [(b"content-length", str(len(request._body)).encode())]
            elif content_type == "application/json" or (
                content_type.startswith("application/") and content_type.endswith("+json")
            ):

                def check_pairs(pairs):
                    for key, value in pairs:
                        if key == "user_id" and value is not None and value != principal.user_id:
                            raise AuthorizationError(denied)
                    return dict(pairs)

                try:
                    json.loads(await request.body(), object_pairs_hook=check_pairs)
                except (json.JSONDecodeError, UnicodeError):
                    return JSONResponse({"detail": "Invalid JSON"}, status_code=422)
            request.state.principal = principal
            context_token = current_principal.set(principal)
            try:
                return await call_next(request)
            finally:
                current_principal.reset(context_token)
        except (AuthenticationError, AuthorizationError) as exc:
            headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
            return JSONResponse({"detail": str(exc)}, status_code=exc.status_code, headers=headers)

    @app.exception_handler(AuthenticationError)
    @app.exception_handler(AuthorizationError)
    async def auth_exception_handler(request, exc):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse({"detail": str(exc)}, status_code=exc.status_code, headers=headers)

    original_openapi = app.openapi

    def scoped_openapi():
        schema = original_openapi()
        schema["paths"] = {
            path: value
            for path, value in schema["paths"].items()
            if path in allowed or path.startswith("/devpilot/")
        }
        if "/workflows/{workflow_id}/runs" in schema["paths"]:
            schema["paths"]["/workflows/{workflow_id}/runs"].pop("get", None)
        return schema

    app.openapi = scoped_openapi
    app.include_router(business_router(settings))
    app.include_router(product_router(settings))
    from devpilot.insights import Insights
    from devpilot.insights_api import insights_router
    from devpilot.observability import TraceSink

    app.state.insights = Insights(
        settings,
        TraceSink(
            settings.db_file,
            secrets=(
                settings.model_api_key.get_secret_value(),
                settings.github_token.get_secret_value(),
                settings.github_write_token.get_secret_value(),
            ),
        ),
    )
    app.include_router(insights_router(app.state.insights))
    from devpilot.knowledge_api import knowledge_router
    from devpilot.knowledge_resources import KnowledgeResources

    app.state.knowledge_resources = KnowledgeResources(settings)
    app.include_router(knowledge_router(app.state.knowledge_resources))
    from devpilot.mcp_api import mcp_router
    from devpilot.mcp_management import MCPManagement

    app.state.mcp_management = MCPManagement(settings)
    app.include_router(mcp_router(app.state.mcp_management))
    # Imported here so each router uses the same configured SQLite database.
    from devpilot.governance.api import governance_router

    app.include_router(governance_router(settings))
    return app


def main():
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=7777)


if __name__ == "__main__":
    main()
