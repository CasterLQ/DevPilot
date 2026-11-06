import asyncio
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from devpilot.auth.contracts import AuthorizationError
from devpilot.auth.policy import Policy
from devpilot.auth.service import AuthService
from devpilot.contracts import MemoryCandidate, TaskScope
from devpilot.events import event_response
from devpilot.memory.service import MemoryService
from devpilot.observability import TraceSink
from devpilot.projects import ProjectRegistry
from devpilot.workflow import build_workflow


def business_router(settings):
    router = APIRouter(prefix="/devpilot")
    memory = MemoryService(settings)
    registry = ProjectRegistry(settings)
    sink = TraceSink(
        settings.db_file,
        secrets=(
            settings.model_api_key.get_secret_value(),
            settings.github_token.get_secret_value(),
            settings.github_write_token.get_secret_value(),
        ),
    )
    active_tasks = set()
    policy = Policy(AuthService(settings.db_file))

    def subject(request, project_id, permission, user_id=None):
        principal = request.state.principal
        if user_id is not None and user_id != principal.user_id:
            raise AuthorizationError(404 if request.method in {"GET", "DELETE"} else 403)
        policy.authorize(principal, project_id, permission, owner_id=principal.user_id)
        try:
            registry.get(project_id)
        except ValueError:
            raise HTTPException(404, "Not found") from None
        return principal.user_id

    def scope(user_id, project_id):
        try:
            registry.get(project_id)
            return TaskScope(
                user_id=user_id,
                project_id=project_id,
                session_id="memory-api",
                task_id=str(uuid4()),
            )
        except ValueError:
            raise HTTPException(400, "Invalid scope") from None

    @router.get("/me")
    def current_identity(request: Request):
        principal = request.state.principal
        visible_projects = []
        with policy.auth.connect() as conn:
            rows = conn.execute(
                "SELECT project_id,role FROM dp_auth_roles WHERE user_id=? ORDER BY project_id,role",
                (principal.user_id,),
            ).fetchall()
        grouped = {}
        for project_id, role in rows:
            if project_id not in registry.projects:
                continue
            grouped.setdefault(project_id, []).append(role)
        visible_projects.extend(
            {"project_id": project_id, "roles": roles} for project_id, roles in grouped.items()
        )
        return {"user_id": principal.user_id, "projects": visible_projects}

    class CaptureRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        user_id: str | None = Field(default=None, min_length=1, max_length=128)
        project_id: str = "default"
        message: str = Field(min_length=1, max_length=8000)

    class UpdateRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        user_id: str | None = None
        project_id: str = "default"
        value: str = Field(min_length=1, max_length=2000)

    class TaskRequest(CaptureRequest):
        session_id: str | None = None
        stream: bool = False

    @router.get("/memories")
    def list_memories(
        request: Request,
        user_id: str | None = None,
        project_id: str = "default",
        level: Literal["user", "project"] | None = Query(None, alias="scope"),
        kind: Literal["user_preference", "project_fact"] | None = None,
        q: str | None = Query(None, max_length=200),
        limit: int | None = Query(None, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        user_id = subject(request, project_id, "memories.read", user_id)
        page = memory.list_page(
            scope(user_id, project_id), level=level, kind=kind, q=q, limit=limit, offset=offset
        )
        subject(request, project_id, "memories.read", user_id)
        return page

    @router.post("/memories/capture")
    @router.post("/memories")
    async def capture(body: CaptureRequest, request: Request):
        user_id = subject(request, body.project_id, "memories.write", body.user_id)
        try:
            items = await memory.capture_explicit(
                scope(user_id, body.project_id),
                body.message,
                authorize=lambda: subject(request, body.project_id, "memories.write", body.user_id),
            )
            return {"memories": [x.model_dump() for x in items]}
        except ValueError:
            raise HTTPException(400, "Invalid or sensitive memory input") from None

    @router.delete("/memories/{memory_id}")
    def delete(
        memory_id: str, request: Request, user_id: str | None = None, project_id: str = "default"
    ):
        user_id = subject(request, project_id, "memories.write", user_id)
        current_scope = scope(user_id, project_id)
        item = next(
            (
                item
                for item in memory.store.list(current_scope)
                if item.id == memory_id and item.kind != "task_episode"
            ),
            None,
        )
        if item is None:
            raise HTTPException(404, "Memory not found")
        subject(request, project_id, "memories.write", user_id)
        if not memory.store.delete(
            current_scope,
            memory_id,
            authorize=lambda: subject(request, project_id, "memories.write", user_id),
        ):
            raise HTTPException(404, "Memory not found")
        subject(request, project_id, "memories.write", user_id)
        return {"deleted": True}

    @router.patch("/memories/{memory_id}")
    def update(memory_id: str, body: UpdateRequest, request: Request):
        user_id = subject(request, body.project_id, "memories.write", body.user_id)
        current_scope = scope(user_id, body.project_id)
        old = next(
            (
                x
                for x in memory.store.list(current_scope)
                if x.id == memory_id and x.kind != "task_episode"
            ),
            None,
        )
        if old is None:
            raise HTTPException(404, "Memory not found")
        data = old.model_dump(include=set(MemoryCandidate.model_fields))
        data.update(value=body.value, source_quote=body.value, source_ref=current_scope.task_id)
        try:
            subject(request, body.project_id, "memories.write", body.user_id)
            updated = memory.store.upsert(
                current_scope,
                MemoryCandidate(**data),
                authorize=lambda: subject(request, body.project_id, "memories.write", body.user_id),
            ).model_dump()
            subject(request, body.project_id, "memories.write", body.user_id)
            return updated
        except ValueError:
            raise HTTPException(400, "Invalid memory value") from None

    @router.post("/tasks")
    async def task(body: TaskRequest, request: Request):
        if request.headers.getlist("last-event-id"):
            raise HTTPException(400, "Reconnect using GET /devpilot/tasks/{task_id}/events")
        user_id = subject(request, body.project_id, "tasks.run", body.user_id)
        scope(user_id, body.project_id)
        bound = []
        try:
            execution = build_workflow(settings, project_id=body.project_id).arun(
                body.message,
                user_id=user_id,
                session_id=body.session_id,
                _on_bound=bound.append,
            )
        except ValueError:
            raise HTTPException(400, "Invalid task input or scope") from None
        task_scope = bound[0]
        if not body.stream:
            try:
                await execution
            except Exception:
                return JSONResponse(sink.result(task_scope), status_code=500)
            return sink.result(task_scope)

        async def run_task():
            try:
                await execution
            except Exception:
                # Workflow wrapper has durably marked ERROR; never expose provider exceptions.
                pass

        running = asyncio.create_task(run_task())
        active_tasks.add(running)
        running.add_done_callback(active_tasks.discard)

        return event_response(
            request,
            sink,
            task_scope,
            lambda: subject(request, body.project_id, "tasks.read", user_id),
        )

    @router.get("/tasks/{task_id}/events")
    def get_task_events(
        task_id: str,
        request: Request,
        user_id: str | None = Query(None, min_length=1, max_length=128),
        project_id: str = "default",
        follow: bool = True,
    ):
        user_id = subject(request, project_id, "tasks.read", user_id)
        current = sink.lookup(user_id, project_id, task_id)
        if current is None:
            raise HTTPException(404, "Task not found")
        cursors = request.headers.getlist("last-event-id")
        if len(cursors) > 1:
            raise HTTPException(400, "Use a single Last-Event-ID")
        try:
            after = sink.event_sequence(current, cursors[0]) if cursors else 0
        except ValueError:
            raise HTTPException(400, "Invalid Last-Event-ID for this task") from None
        return event_response(
            request,
            sink,
            current,
            lambda: subject(request, project_id, "tasks.read", user_id),
            after=after,
            follow=follow,
        )

    @router.get("/tasks/{task_id}")
    def get_task(
        task_id: str,
        request: Request,
        user_id: str | None = Query(None, min_length=1, max_length=128),
        project_id: str = "default",
    ):
        user_id = subject(request, project_id, "tasks.read", user_id)
        # Lookup requires the server-created binding before reading any native session.
        current = sink.lookup(user_id, project_id, task_id)
        if current is None:
            raise HTTPException(404, "Task not found")
        return sink.result(current)

    return router
