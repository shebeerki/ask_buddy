"""The signed-in user's documents: upload, list, view, replace, delete (specs 002, 003, 005).

Reading follows the search scope (own uploads, and the user's classes' ready materials); changing
needs the uploader, a teacher of the document's class, or an admin (spec 016).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse

from app.access import search_scope
from app.api.schemas.documents import (
    ChapterOut,
    ClassTopicsOut,
    DocumentList,
    DocumentOut,
    SearchableOut,
    document_out,
)
from app.db.models import Document
from app.db.repositories.documents import DocumentRepository
from app.dependencies import ApprovedUser, SessionDep, TeacherUser
from app.documents.service import (
    DocumentNotFoundError,
    DocumentService,
    DuplicateDocumentError,
    FileRejectedError,
    receive_file,
)
from app.ingestion.parsers import DOCX_MIME
from app.ingestion.service import IngestionService
from app.llm.embeddings import get_embedder
from app.notifications.service import get_notifier

router = APIRouter(prefix="/documents", tags=["documents"])


def _duplicate(exc: DuplicateDocumentError) -> JSONResponse:
    # 409 body per spec 002 AC-17: the client can link to the existing document.
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": str(exc), "existing_id": str(exc.existing.id)},
    )


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses={409: {}, 413: {}, 415: {}, 422: {}},
)
async def upload_document(
    file: Annotated[UploadFile, File()],
    user: TeacherUser,  # students don't upload (spec 016 AC-28)
    session: SessionDep,
    background: BackgroundTasks,
) -> DocumentOut:
    document_id = uuid.uuid4()
    # The stored name is the document id, never the user's file name.
    try:
        received = await receive_file(file, str(document_id))
    except FileRejectedError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None

    repo = DocumentRepository(session)
    existing = await repo.get_by_hash(user.id, received.content_hash)
    if existing is not None:
        received.discard()
        return _duplicate(DuplicateDocumentError(existing))  # type: ignore[return-value]  # 409 body

    try:
        document = await repo.create(
            Document(
                id=document_id,
                owner_id=user.id,
                filename=received.filename,
                mime_type=received.mime_type,
                size_bytes=received.size,
                storage_path=str(received.path),
                content_hash=received.content_hash,
            )
        )
        await session.commit()
    except BaseException:
        received.discard()
        raise

    background.add_task(IngestionService(get_embedder()).process, document.id)
    return document_out(document, 0)


@router.get("")
async def list_documents(
    user: ApprovedUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentList:
    items, total = await DocumentRepository(session).list_with_counts(user.id, limit, offset)
    return DocumentList(items=[document_out(i.document, i.chunk_count) for i in items], total=total)


@router.get("/searchable")
async def searchable_documents(user: ApprovedUser, session: SessionDep) -> SearchableOut:
    """How many documents chat searches for this user (spec 016 AC-15): the same scope as
    retrieval, ready documents only. Declared before `/{document_id}`, which would match it."""
    own, shared = await DocumentRepository(session).searchable_counts(
        await search_scope(session, user)
    )
    return SearchableOut(own=own, class_materials=shared, total=own + shared)


@router.get("/topics")
async def document_topics(user: ApprovedUser, session: SessionDep) -> list[ClassTopicsOut]:
    """What a question can be narrowed to: the ready files of each class this user searches,
    with their subjects (spec 017 AC-3). Declared before `/{document_id}`."""
    classes: dict[uuid.UUID, ClassTopicsOut] = {}
    scope = await search_scope(session, user)
    for t in await DocumentRepository(session).topic_documents(scope):
        topics = classes.setdefault(
            t.class_id,
            ClassTopicsOut(
                class_id=t.class_id,
                grade_name=t.grade_name,
                school_name=t.school_name,
                chapters=[],
            ),
        )
        title = t.document.title or t.document.filename
        topics.chapters.append(ChapterOut(id=t.document.id, title=title, subject=t.subject))
    return list(classes.values())


@router.get("/{document_id}", responses={404: {}})
async def get_document(
    document_id: uuid.UUID, user: ApprovedUser, session: SessionDep
) -> DocumentOut:
    repo = DocumentRepository(session)
    document = await repo.get_readable(await search_scope(session, user), document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document_out(document, await repo.chunk_count(document.id))


@router.get("/{document_id}/file", responses={404: {}}, response_class=FileResponse)
async def view_document_file(
    document_id: uuid.UUID, user: ApprovedUser, session: SessionDep
) -> FileResponse:
    """The file exactly as uploaded, shown inline. Markdown and text are sent as plain text,
    and nosniff stops a browser from guessing a riskier type (e.g. HTML) from the content."""
    try:
        document = await DocumentService(session, get_notifier()).stored_file(
            await search_scope(session, user), document_id
        )
    except DocumentNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.") from None
    return stored_file_response(document)


def stored_file_response(document: Document) -> FileResponse:
    """PDFs inline; Word files as a download (browsers can't show them); Markdown and text as
    plain text. nosniff stops a browser from guessing a riskier type (e.g. HTML)."""
    inline = True
    if document.mime_type == "application/pdf":
        media_type = "application/pdf"
    elif document.mime_type == DOCX_MIME:
        media_type, inline = DOCX_MIME, False
    else:
        media_type = "text/plain; charset=utf-8"
    return FileResponse(
        document.storage_path,
        media_type=media_type,
        filename=document.filename,
        content_disposition_type="inline" if inline else "attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.put(
    "/{document_id}/file",
    status_code=status.HTTP_202_ACCEPTED,
    responses={404: {}, 409: {}, 413: {}, 415: {}, 422: {}},
)
async def replace_document_file(
    document_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    user: TeacherUser,  # students don't upload (spec 016 AC-28)
    session: SessionDep,
    background: BackgroundTasks,
) -> DocumentOut:
    """Replace the file and re-index it. Old chunks are deleted at once; embedding_cache is
    kept, so passages that didn't change are not embedded again."""
    service = DocumentService(session, get_notifier())
    try:
        document, reprocess = await service.replace(user, document_id, file)
    except DocumentNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.") from None
    except FileRejectedError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    except DuplicateDocumentError as exc:
        return _duplicate(exc)  # type: ignore[return-value]  # 409 body as on upload
    if reprocess:
        background.add_task(IngestionService(get_embedder()).process, document.id)
        return document_out(document, 0)
    return document_out(document, await DocumentRepository(session).chunk_count(document.id))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {}})
async def delete_document(document_id: uuid.UUID, user: ApprovedUser, session: SessionDep) -> None:
    """Delete the document, its chunks and its file. embedding_cache entries are kept."""
    try:
        await DocumentService(session, get_notifier()).delete(user, document_id)
    except DocumentNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.") from None
