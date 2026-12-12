"""Website admin: people, teachers' classes and every resource in the portal
(spec 016 AC-3, AC-12, AC-23 to AC-25, AC-27). Every route needs an approved admin (AC-26)."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Response, status
from fastapi.responses import FileResponse

from app.accounts.service import AccountError, AccountService
from app.api.pagination import Page, encode_cursor, list_name, read_cursor
from app.api.routes.documents import stored_file_response
from app.api.schemas.admin import (
    AdminUserOut,
    DecisionIn,
    ResourceOut,
    ResourceStatusFilter,
    ResourceSummary,
)
from app.api.schemas.documents import document_out
from app.db.models import UserRole, UserStatus
from app.db.repositories.documents import ResourceFilters, ResourceRepository, ResourceRow
from app.db.repositories.schools import SchoolRepository
from app.db.repositories.users import UserFilters, UserRepository
from app.dependencies import AdminUser, SessionDep
from app.documents.service import DocumentNotFoundError, DocumentService
from app.ingestion.service import IngestionService
from app.llm.embeddings import get_embedder
from app.notifications.service import get_notifier
from app.review.service import ReviewError, ReviewService

router = APIRouter(prefix="/admin", tags=["admin"])


# --- people


@router.get("/users")
async def list_users(
    admin: AdminUser,
    session: SessionDep,
    role: UserRole | None = None,
    user_status: Annotated[UserStatus | None, Query(alias="status")] = None,
    school_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> Page[AdminUserOut]:
    filters = UserFilters(
        role=role.value if role else None,
        status=user_status.value if user_status else None,
        school_id=school_id,
        q=q,
    )
    name = list_name("admin-users", filters.__dict__)
    after = read_cursor(cursor, admin.id, name)
    users, total = await UserRepository(session).list_page(filters, after, limit + 1)
    more = len(users) > limit
    users = users[:limit]
    next_cursor = (
        encode_cursor(admin.id, name, (users[-1].created_at, users[-1].id)) if more else None
    )
    items = await AccountService(session, get_notifier()).admin_views(users)
    return Page(items=items, next_cursor=next_cursor, total=total)


@router.post("/users/{user_id}/decision", responses={404: {}, 409: {}})
async def decide_user(
    user_id: uuid.UUID, body: DecisionIn, admin: AdminUser, session: SessionDep
) -> AdminUserOut:
    accounts = AccountService(session, get_notifier())
    try:
        user = await accounts.decide(admin, user_id, body.decision == "approve", body.note)
    except AccountError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    await session.commit()
    await session.refresh(user)
    return (await accounts.admin_views([user]))[0]


@router.put(
    "/teachers/{teacher_id}/classes/{class_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {}},
)
async def assign_teacher(
    teacher_id: uuid.UUID, class_id: uuid.UUID, admin: AdminUser, session: SessionDep
) -> Response:
    """AC-12: a teacher can be added to any class of any school."""
    teacher = await UserRepository(session).get(teacher_id)
    if teacher is None or teacher.role != UserRole.teacher.value:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Teacher not found.")
    schools = SchoolRepository(session)
    if await schools.get_class(class_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Class not found.")
    await schools.add_teacher(teacher_id, class_id, assigned_by=admin.id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/teachers/{teacher_id}/classes/{class_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_teacher(
    teacher_id: uuid.UUID, class_id: uuid.UUID, admin: AdminUser, session: SessionDep
) -> Response:
    await SchoolRepository(session).remove_teacher(teacher_id, class_id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- resources


def resource_out(row: ResourceRow) -> ResourceOut:
    doc = row.document
    return ResourceOut(
        **document_out(doc, row.chunk_count).model_dump(),
        owner_id=doc.owner_id,
        uploader_email=row.uploader_email,
        uploader_role=row.uploader_role,
        school_name=row.school_name,
        class_name=row.class_name,
        batch_name=row.batch_name,
        review_note=doc.review_note,
        reviewed_at=doc.reviewed_at,
    )


def _filters(
    resource_status: ResourceStatusFilter | None,
    uploader: str | None,
    school_id: uuid.UUID | None,
    class_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    q: str | None,
) -> ResourceFilters:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "date_from is after date_to.")
    return ResourceFilters(resource_status, uploader, school_id, class_id, date_from, date_to, q)


StatusQuery = Annotated[ResourceStatusFilter | None, Query(alias="status")]
TextQuery = Annotated[str | None, Query(max_length=200)]


@router.get("/resources")
async def list_resources(
    admin: AdminUser,
    session: SessionDep,
    resource_status: StatusQuery = None,
    uploader: TextQuery = None,
    school_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: TextQuery = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> Page[ResourceOut]:
    """AC-24: newest first, any combination of filters, cursor pages with the total."""
    f = _filters(resource_status, uploader, school_id, class_id, date_from, date_to, q)
    name = list_name("admin-resources", f.__dict__)
    after = read_cursor(cursor, admin.id, name)
    rows, total = await ResourceRepository(session).page(f, after, limit + 1)
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = (
        encode_cursor(admin.id, name, (rows[-1].document.created_at, rows[-1].document.id))
        if more
        else None
    )
    return Page(items=[resource_out(r) for r in rows], next_cursor=next_cursor, total=total)


@router.get("/resources/summary")
async def resources_summary(
    admin: AdminUser,
    session: SessionDep,
    uploader: TextQuery = None,
    school_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: TextQuery = None,
) -> ResourceSummary:
    f = _filters(None, uploader, school_id, class_id, date_from, date_to, q)
    return ResourceSummary(counts=await ResourceRepository(session).summary(f))


@router.get("/resources/{document_id}", responses={404: {}})
async def get_resource(
    document_id: uuid.UUID, admin: AdminUser, session: SessionDep
) -> ResourceOut:
    row = await ResourceRepository(session).get(document_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found.")
    return resource_out(row)


@router.get("/resources/{document_id}/file", response_class=FileResponse, responses={404: {}})
async def resource_file(
    document_id: uuid.UUID, admin: AdminUser, session: SessionDep
) -> FileResponse:
    """AC-25: admins open any resource, held ones included, to review it."""
    try:
        document = await DocumentService(session, get_notifier()).stored_file(None, document_id)
    except DocumentNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found.") from None
    return stored_file_response(document)


@router.post("/resources/{document_id}/decision", responses={404: {}, 409: {}})
async def decide_resource(
    document_id: uuid.UUID,
    body: DecisionIn,
    admin: AdminUser,
    session: SessionDep,
    background: BackgroundTasks,
) -> ResourceOut:
    """AC-23: approve (index it, without a second review) or reject a held file."""
    try:
        document, reprocess = await ReviewService(session, get_notifier()).decide(
            admin, document_id, body.decision == "approve", body.note
        )
    except ReviewError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    if reprocess:
        background.add_task(IngestionService(get_embedder()).process, document.id)
    row = await ResourceRepository(session).get(document.id)
    assert row is not None  # noqa: S101  # just decided
    return resource_out(row)
