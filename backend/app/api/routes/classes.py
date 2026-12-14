"""A class seen by its teachers (and admins): students to approve, materials uploaded in tracked
batches (spec 016 AC-4, AC-13, AC-14, AC-16). Members read the class's ready materials (AC-18).

A class the teacher doesn't teach is 404 to them (AC-26).
"""

import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)

from app.access import can_manage_class, class_ids_of
from app.accounts.service import AccountError, AccountService
from app.api.pagination import Page, encode_cursor, list_name, read_cursor
from app.api.schemas.admin import AdminUserOut, DecisionIn
from app.api.schemas.documents import (
    BatchDetail,
    BatchFileResult,
    BatchOut,
    BatchUpdate,
    BatchUploadOut,
    DocumentOut,
    document_out,
)
from app.api.schemas.schools import ClassOut
from app.config import settings
from app.db.models import SchoolClass, User, UserRole, UserStatus
from app.db.repositories.documents import DocumentRepository
from app.db.repositories.schools import BatchWithCounts, SchoolRepository
from app.db.repositories.users import UserFilters, UserRepository
from app.dependencies import ApprovedUser, SessionDep, TeacherUser
from app.ingestion.service import IngestionService
from app.llm.embeddings import get_embedder
from app.materials.service import MaterialsService
from app.notifications.service import get_notifier

router = APIRouter(tags=["classes"])


async def _managed_class(session: SessionDep, user: User, class_id: uuid.UUID) -> SchoolClass:
    school_class = await SchoolRepository(session).get_class(class_id)
    if school_class is None or not await can_manage_class(session, user, class_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Class not found.")
    return school_class


def _batch_out(b: BatchWithCounts) -> BatchOut:
    return BatchOut(
        id=b.batch.id,
        class_id=b.batch.class_id,
        name=b.batch.name,
        subject=b.batch.subject,
        uploaded_by=b.batch.uploaded_by,
        uploader_email=b.uploader_email,
        created_at=b.batch.created_at,
        counts=b.counts,
        total=sum(b.counts.values()),
    )


@router.get("/classes/mine")
async def my_classes(user: TeacherUser, session: SessionDep) -> list[ClassOut]:
    """The classes a teacher teaches; every class for an admin."""
    repo = SchoolRepository(session)
    if user.role == UserRole.admin.value:
        classes = await repo.all_classes()
    else:
        classes = await repo.classes_by_ids(await repo.teacher_class_ids(user.id))
        classes.sort(key=lambda c: (c.school.name, c.grade_level.sort_order))
    return [ClassOut.of(c, c.school.name) for c in classes]


@router.get("/classes/{class_id}/students", responses={404: {}})
async def class_students(
    class_id: uuid.UUID,
    user: TeacherUser,
    session: SessionDep,
    student_status: Annotated[UserStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> Page[AdminUserOut]:
    await _managed_class(session, user, class_id)
    filters = UserFilters(
        role=UserRole.student.value,
        status=student_status.value if student_status else None,
        class_id=class_id,
    )
    name = list_name("class-students", filters.__dict__)
    after = read_cursor(cursor, user.id, name)
    students, total = await UserRepository(session).list_page(filters, after, limit + 1)
    more = len(students) > limit
    students = students[:limit]
    next_cursor = (
        encode_cursor(user.id, name, (students[-1].created_at, students[-1].id)) if more else None
    )
    items = await AccountService(session, get_notifier()).admin_views(students)
    return Page(items=items, next_cursor=next_cursor, total=total)


@router.post("/classes/{class_id}/students/{student_id}/decision", responses={404: {}, 409: {}})
async def decide_student(
    class_id: uuid.UUID,
    student_id: uuid.UUID,
    body: DecisionIn,
    user: TeacherUser,
    session: SessionDep,
) -> AdminUserOut:
    await _managed_class(session, user, class_id)
    student = await UserRepository(session).get(student_id)
    if student is None or student.class_id != class_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found.")
    accounts = AccountService(session, get_notifier())
    try:
        student = await accounts.decide(user, student_id, body.decision == "approve", body.note)
    except AccountError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    await session.commit()
    await session.refresh(student)
    return (await accounts.admin_views([student]))[0]


@router.post(
    "/classes/{class_id}/batches",
    status_code=status.HTTP_201_CREATED,
    responses={404: {}, 413: {}, 422: {}},
)
async def upload_batch(
    class_id: uuid.UUID,
    user: TeacherUser,
    session: SessionDep,
    background: BackgroundTasks,
    name: Annotated[str, Form(min_length=1, max_length=160)],
    files: Annotated[list[UploadFile], File()],
    subject: Annotated[str | None, Form(max_length=80)] = None,
) -> BatchUploadOut:
    """AC-13: up to MAX_BATCH_FILES files as one named batch; each file is accepted or
    rejected on its own, and accepted ones are reviewed and indexed like any upload."""
    await _managed_class(session, user, class_id)
    if not files:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose at least one file.")
    if len(files) > settings.MAX_BATCH_FILES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Upload at most {settings.MAX_BATCH_FILES} files at a time.",
        )
    batch, results = await MaterialsService(session).upload_batch(
        user, class_id, name.strip(), files, subject
    )
    ingestion = IngestionService(get_embedder())
    for result in results:
        if result.document is not None:
            background.add_task(ingestion.process, result.document.id)
    counts = await SchoolRepository(session).batch_counts([batch.id])
    return BatchUploadOut(
        batch=_batch_out(BatchWithCounts(batch, user.email, counts.get(batch.id, {}))),
        files=[
            BatchFileResult(
                filename=r.filename,
                document=document_out(r.document, 0) if r.document else None,
                error=r.error,
                existing_id=r.existing_id,
                note=r.note,
            )
            for r in results
        ],
    )


@router.get("/classes/{class_id}/batches", responses={404: {}})
async def list_batches(
    class_id: uuid.UUID,
    user: TeacherUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> Page[BatchOut]:
    """AC-14: newest first, each with its files counted per status."""
    await _managed_class(session, user, class_id)
    name = list_name("class-batches", {"class_id": class_id})
    after = read_cursor(cursor, user.id, name)
    batches = await SchoolRepository(session).list_batches(class_id, after, limit + 1)
    more = len(batches) > limit
    batches = batches[:limit]
    next_cursor = (
        encode_cursor(user.id, name, (batches[-1].batch.created_at, batches[-1].batch.id))
        if more
        else None
    )
    return Page(items=[_batch_out(b) for b in batches], next_cursor=next_cursor)


@router.get("/batches/{batch_id}", responses={404: {}})
async def get_batch(batch_id: uuid.UUID, user: TeacherUser, session: SessionDep) -> BatchDetail:
    repo = SchoolRepository(session)
    batch = await repo.get_batch(batch_id)
    if batch is None or not await can_manage_class(session, user, batch.class_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found.")
    uploader = await UserRepository(session).get(batch.uploaded_by) if batch.uploaded_by else None
    counts = (await repo.batch_counts([batch.id])).get(batch.id, {})
    documents = await DocumentRepository(session).batch_documents(batch.id)
    out = _batch_out(BatchWithCounts(batch, uploader.email if uploader else None, counts))
    return BatchDetail(
        **out.model_dump(),
        documents=[document_out(d.document, d.chunk_count) for d in documents],
    )


@router.patch("/batches/{batch_id}", responses={404: {}})
async def update_batch(
    batch_id: uuid.UUID, body: BatchUpdate, user: TeacherUser, session: SessionDep
) -> BatchOut:
    """Change or clear an upload's subject (spec 017 AC-2). No re-indexing is needed."""
    repo = SchoolRepository(session)
    batch = await repo.get_batch(batch_id)
    if batch is None or not await can_manage_class(session, user, batch.class_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found.")
    batch.subject = await repo.subject_for(batch.class_id, body.subject)
    await session.commit()
    await session.refresh(batch)
    uploader = await UserRepository(session).get(batch.uploaded_by) if batch.uploaded_by else None
    counts = (await repo.batch_counts([batch.id])).get(batch.id, {})
    return _batch_out(BatchWithCounts(batch, uploader.email if uploader else None, counts))


@router.get("/classes/{class_id}/documents", responses={404: {}})
async def class_documents(
    class_id: uuid.UUID,
    user: ApprovedUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> Page[DocumentOut]:
    """AC-18: members read the class's ready materials; teachers and admins see every file."""
    manages = await can_manage_class(session, user, class_id)
    if not manages and class_id not in await class_ids_of(session, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Class not found.")
    name = list_name("class-documents", {"class_id": class_id, "all": manages})
    after = read_cursor(cursor, user.id, name)
    rows, total = await DocumentRepository(session).class_page(
        class_id, after, limit + 1, ready_only=not manages
    )
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = (
        encode_cursor(user.id, name, (rows[-1].document.created_at, rows[-1].document.id))
        if more
        else None
    )
    return Page(
        items=[document_out(r.document, r.chunk_count) for r in rows],
        next_cursor=next_cursor,
        total=total,
    )
