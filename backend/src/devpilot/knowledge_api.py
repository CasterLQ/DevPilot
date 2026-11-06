import json

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=128)

    @model_validator(mode="before")
    @classmethod
    def valid_utf8_json(cls, value):
        # Prevent invalid Unicode in validation error inputs from breaking JSONResponse.
        try:
            json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, UnicodeError):
            raise HTTPException(400, "Request must contain valid UTF-8 JSON") from None
        return value


class DocumentUpload(ProjectRequest):
    filename: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=65536)


class KnowledgeSearch(ProjectRequest):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=5)


def knowledge_router(resources):
    router = APIRouter(prefix="/devpilot/knowledge", tags=["Project knowledge"])

    @router.get("/documents")
    def documents(
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
        q: str | None = Query(None, max_length=200),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        return resources.documents(
            request.state.principal, project_id, q=q, limit=limit, offset=offset
        )

    @router.post("/documents", status_code=201)
    def upload(body: DocumentUpload, request: Request):
        return resources.upload(
            request.state.principal, body.project_id, body.filename, body.content
        )

    @router.delete("/documents/{document_id}")
    def delete(
        document_id: str,
        request: Request,
        project_id: str = Query(..., min_length=1, max_length=128),
    ):
        return resources.delete(request.state.principal, project_id, document_id)

    @router.post("/reindex")
    def reindex(body: ProjectRequest, request: Request):
        return resources.reindex(request.state.principal, body.project_id)

    @router.post("/documents/{document_id}/reindex")
    def reindex_document(document_id: str, body: ProjectRequest, request: Request):
        return resources.reindex(request.state.principal, body.project_id, document_id)

    @router.get("/index")
    def index_status(request: Request, project_id: str = Query(..., min_length=1, max_length=128)):
        return resources.index_status(request.state.principal, project_id)

    @router.post("/search")
    def search(body: KnowledgeSearch, request: Request):
        return resources.search(request.state.principal, body.project_id, body.query, body.limit)

    return router
