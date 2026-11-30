"""Document endpoints. Every handler receives a verified tenant and passes it to the service layer."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile, status

from app.config import get_settings
from app.deps import CurrentTenant, DbSession, Storage
from app.models import Classification
from app.schemas import DocumentDetailOut, DocumentListOut, DocumentOut, IngestionJobOut, UploadResponse
from app.services import documents as svc

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    tenant: CurrentTenant,
    session: DbSession,
    storage: Storage,
    response: Response,
    file: Annotated[UploadFile, File()],
    classification: Annotated[Classification | None, Form()] = None,
) -> UploadResponse:
    settings = get_settings()
    data = await file.read()
    try:
        result = await svc.create_from_upload(
            session,
            storage,
            tenant,
            filename=file.filename or "upload",
            data=data,
            max_bytes=settings.max_upload_mb * 1024 * 1024,
            classification=classification,
        )
    except svc.UnsupportedFileType as e:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(e)) from e
    except svc.FileTooLarge as e:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(e)) from e

    if result.duplicate:
        response.status_code = status.HTTP_200_OK  # nothing was created
    return UploadResponse(
        document=DocumentOut.model_validate(result.document),
        job_id=result.job.id if result.job else None,
        duplicate=result.duplicate,
    )


@router.get("", response_model=DocumentListOut)
async def list_documents(
    tenant: CurrentTenant,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentListOut:
    items, total = await svc.list_documents(session, tenant, limit=limit, offset=offset)
    return DocumentListOut(items=[DocumentOut.model_validate(d) for d in items], total=total)


@router.get("/{document_id}", response_model=DocumentDetailOut)
async def get_document(tenant: CurrentTenant, session: DbSession, document_id: UUID) -> DocumentDetailOut:
    document = await svc.get_document(session, tenant, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    jobs = await svc.jobs_for_document(session, document)
    count = await svc.chunk_count(session, document)
    out = DocumentDetailOut.model_validate(document)
    out.jobs = [IngestionJobOut.model_validate(j) for j in jobs]
    out.chunk_count = count
    return out


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(tenant: CurrentTenant, session: DbSession, storage: Storage, document_id: UUID) -> None:
    document = await svc.get_document(session, tenant, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    await svc.delete_document(session, storage, document)
