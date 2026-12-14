"""Documents and their chunks. Every read is scoped to an owner (constitution rule 4)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import (
    ColumnElement,
    and_,
    delete,
    exists,
    false,
    func,
    insert,
    literal,
    or_,
    select,
    true,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Chunk,
    Document,
    DocumentStatus,
    GradeLevel,
    School,
    SchoolClass,
    UploadBatch,
    User,
)
from app.db.repositories.pagination import after_key
from app.db.repositories.search import SearchScope


def readable(scope: SearchScope) -> ColumnElement[bool]:
    """Documents a scope may open: its own, and its classes' ready materials (ADR 0020)."""
    class_docs = (
        and_(
            Document.class_id.in_(scope.class_ids),
            Document.status == DocumentStatus.indexed.value,
        )
        if scope.class_ids
        else false()
    )
    return or_(Document.owner_id == scope.owner_id, class_docs)


@dataclass(frozen=True)
class Topic:
    """What a question is narrowed to; every part is optional (spec 017)."""

    class_id: uuid.UUID | None = None
    subject: str | None = None
    document_id: uuid.UUID | None = None

    @property
    def empty(self) -> bool:
        return self.class_id is None and not self.subject and self.document_id is None


@dataclass(frozen=True)
class TopicDocument:
    """A ready class file with what the pickers show about it."""

    document: Document
    subject: str | None
    class_id: uuid.UUID
    grade_name: str
    school_name: str


@dataclass(frozen=True)
class DocumentWithCount:
    document: Document
    chunk_count: int


# The admin page's status filter (spec 016 AC-24) in terms of document statuses.
RESOURCE_STATUS = {
    "pending_verification": [DocumentStatus.pending_verification.value],
    "successful": [DocumentStatus.indexed.value],
    "rejected": [DocumentStatus.rejected.value],
    "failed": [DocumentStatus.failed.value],
    "processing": [DocumentStatus.pending.value, DocumentStatus.processing.value],
}


@dataclass(frozen=True)
class ResourceFilters:
    status: str | None = None  # a RESOURCE_STATUS key
    uploader: str | None = None  # email contains
    school_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None
    date_from: date | None = None
    date_to: date | None = None  # inclusive
    q: str | None = None  # file name or title contains


@dataclass(frozen=True)
class ResourceRow:
    document: Document
    chunk_count: int
    uploader_email: str
    uploader_role: str
    school_name: str | None
    class_name: str | None
    batch_name: str | None


def _like(text: str) -> str:
    escaped = text.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class DocumentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, document: Document) -> Document:
        self.session.add(document)
        await self.session.flush()
        await self.session.refresh(document)
        return document

    async def get(self, document_id: uuid.UUID) -> Document | None:
        return await self.session.get(Document, document_id)

    async def get_owned(self, owner_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        result = await self.session.execute(
            select(Document).where(Document.id == document_id, Document.owner_id == owner_id)
        )
        return result.scalar_one_or_none()

    async def get_readable(self, scope: SearchScope, document_id: uuid.UUID) -> Document | None:
        result = await self.session.execute(
            select(Document).where(Document.id == document_id, readable(scope))
        )
        return result.scalar_one_or_none()

    async def lock(self, document_id: uuid.UUID) -> Document | None:
        """Row-locked until the transaction ends; the caller checks permission."""
        result = await self.session.execute(
            select(Document).where(Document.id == document_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def lock_owned(self, owner_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        """The owner's document, row-locked until the transaction ends (replace, delete)."""
        result = await self.session.execute(
            select(Document)
            .where(Document.id == document_id, Document.owner_id == owner_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def lock_content_hash(self, document_id: uuid.UUID) -> str | None:
        """Ingestion: lock the row and read which file version it holds (None if deleted)."""
        result = await self.session.execute(
            select(Document.content_hash).where(Document.id == document_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def delete(self, document_id: uuid.UUID) -> None:
        """Delete the row; chunks go with it (ON DELETE CASCADE). embedding_cache stays."""
        await self.session.execute(delete(Document).where(Document.id == document_id))

    async def delete_chunks(self, document_id: uuid.UUID) -> None:
        await self.session.execute(delete(Chunk).where(Chunk.document_id == document_id))

    async def status_counts(self, scope: SearchScope) -> dict[str, int]:
        """How many documents the scope searches are in each status: the user's own and their
        classes' materials."""
        in_scope = or_(
            Document.owner_id == scope.owner_id,
            Document.class_id.in_(scope.class_ids) if scope.class_ids else false(),
        )
        rows = await self.session.execute(
            select(Document.status, func.count()).where(in_scope).group_by(Document.status)
        )
        return {str(status): int(count) for status, count in rows.all()}

    async def searchable_counts(self, scope: SearchScope) -> tuple[int, int]:
        """Ready documents the scope searches: (personal uploads, class materials)."""
        rows = await self.session.execute(
            select(Document.class_id.is_(None), func.count())
            .where(readable(scope), Document.status == DocumentStatus.indexed.value)
            .group_by(Document.class_id.is_(None))
        )
        counts = {bool(personal): int(count) for personal, count in rows.all()}
        return counts.get(True, 0), counts.get(False, 0)

    async def topic_document_ids(self, scope: SearchScope, topic: Topic) -> tuple[uuid.UUID, ...]:
        """The ready documents a pick means, within the scope: a pick can't widen it (AC-5)."""
        stmt = (
            select(Document.id)
            .outerjoin(UploadBatch, UploadBatch.id == Document.batch_id)
            .where(readable(scope), Document.status == DocumentStatus.indexed.value)
        )
        if topic.class_id is not None:
            stmt = stmt.where(Document.class_id == topic.class_id)
        if topic.subject:
            stmt = stmt.where(func.lower(UploadBatch.subject) == func.lower(topic.subject))
        if topic.document_id is not None:
            stmt = stmt.where(Document.id == topic.document_id)
        return tuple((await self.session.execute(stmt)).scalars().all())

    async def topic_documents(self, scope: SearchScope) -> list[TopicDocument]:
        """Every ready class file in the scope, by school and grade, then in upload order."""
        rows = await self.session.execute(
            select(Document, UploadBatch.subject, SchoolClass.id, GradeLevel.name, School.name)
            .join(SchoolClass, SchoolClass.id == Document.class_id)
            .join(GradeLevel, GradeLevel.id == SchoolClass.grade_level_id)
            .join(School, School.id == SchoolClass.school_id)
            .outerjoin(UploadBatch, UploadBatch.id == Document.batch_id)
            .where(readable(scope), Document.status == DocumentStatus.indexed.value)
            .order_by(
                School.name,
                GradeLevel.sort_order,
                UploadBatch.created_at,
                Document.batch_position,
                Document.id,
            )
        )
        return [TopicDocument(*row) for row in rows.all()]

    async def get_by_hash(
        self, owner_id: uuid.UUID, content_hash: str, class_id: uuid.UUID | None = None
    ) -> Document | None:
        """The same file from the same owner, for the same class (or personal when None); the
        oldest if the content is there under several names (spec 019)."""
        same_class = (
            Document.class_id.is_(None) if class_id is None else Document.class_id == class_id
        )
        result = await self.session.execute(
            select(Document)
            .where(Document.owner_id == owner_id, Document.content_hash == content_hash, same_class)
            .order_by(Document.created_at, Document.id)
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def same_content(
        self, content_hash: str, class_id: uuid.UUID | None, owner_id: uuid.UUID
    ) -> list[Document]:
        """Files with these bytes in the class, from any uploader; for a personal file (no
        class), the owner's personal files. Oldest first (spec 019)."""
        where = (
            Document.class_id == class_id
            if class_id is not None
            else and_(Document.class_id.is_(None), Document.owner_id == owner_id)
        )
        result = await self.session.execute(
            select(Document)
            .where(where, Document.content_hash == content_hash)
            .order_by(Document.created_at, Document.id)
        )
        return list(result.scalars().all())

    async def ready_twin(self, document: Document, model: str) -> Document | None:
        """Another indexed file with the same bytes, in the same class (or the owner's personal
        files), whose chunks all come from `model`: its chunks can be copied (ADR 0025)."""
        stale = exists().where(Chunk.document_id == Document.id, Chunk.embedding_model != model)
        has_chunks = exists().where(Chunk.document_id == Document.id)
        same_place = (
            Document.class_id == document.class_id
            if document.class_id is not None
            else and_(Document.class_id.is_(None), Document.owner_id == document.owner_id)
        )
        result = await self.session.execute(
            select(Document)
            .where(
                Document.id != document.id,
                Document.content_hash == document.content_hash,
                Document.status == DocumentStatus.indexed.value,
                same_place,
                has_chunks,
                ~stale,
            )
            .order_by(Document.created_at, Document.id)
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def copy_chunks(self, source_id: uuid.UUID, target: Document) -> int:
        """Replace `target`'s chunks with copies of `source_id`'s current chunks, re-labelled
        with the target's id, owner, class and filter columns. Vectors are copied, not
        recomputed. Runs in the caller's transaction. Returns the number copied."""
        await self.session.execute(delete(Chunk).where(Chunk.document_id == target.id))
        columns = [
            "document_id",
            "owner_id",
            "class_id",
            "chunk_index",
            "title",
            "heading_path",
            "content",
            "token_count",
            "page_number",
            "doc_type",
            "access_level",
            "is_current",
            "embedding",
            "embedding_model",
            "content_hash",
            "metadata_",
        ]
        source = select(
            literal(target.id, Chunk.document_id.type),
            literal(target.owner_id, Chunk.owner_id.type),
            literal(target.class_id, Chunk.class_id.type),
            Chunk.chunk_index,
            Chunk.title,
            Chunk.heading_path,
            Chunk.content,
            Chunk.token_count,
            Chunk.page_number,
            literal(target.doc_type, Chunk.doc_type.type),
            literal(target.access_level, Chunk.access_level.type),
            true(),
            Chunk.embedding,
            Chunk.embedding_model,
            Chunk.content_hash,
            Chunk.metadata_,
        ).where(Chunk.document_id == source_id, Chunk.is_current)
        result = await self.session.execute(
            insert(Chunk).from_select([getattr(Chunk, c) for c in columns], source)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]  # CursorResult

    async def chunk_count(self, document_id: uuid.UUID) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Chunk).where(Chunk.document_id == document_id)
        )
        return int(result.scalar_one())

    async def list_with_counts(
        self, owner_id: uuid.UUID, limit: int, offset: int
    ) -> tuple[list[DocumentWithCount], int]:
        counts = (
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == Document.id)
            .correlate(Document)
            .scalar_subquery()
        )
        # Personal uploads only: class materials are listed per class.
        mine = and_(Document.owner_id == owner_id, Document.class_id.is_(None))
        rows = await self.session.execute(
            select(Document, counts)
            .where(mine)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        total = await self.session.execute(select(func.count()).select_from(Document).where(mine))
        items = [DocumentWithCount(doc, int(count)) for doc, count in rows.all()]
        return items, int(total.scalar_one())

    async def class_page(
        self,
        class_id: uuid.UUID,
        after: tuple[object, ...] | None,
        limit: int,
        *,
        ready_only: bool,
    ) -> tuple[list[DocumentWithCount], int]:
        """A class's materials, newest first."""
        where: list[ColumnElement[bool]] = [Document.class_id == class_id]
        if ready_only:
            where.append(Document.status == DocumentStatus.indexed.value)
        stmt = select(Document, _chunk_count()).where(*where)
        if (cond := after_key([Document.created_at, Document.id], after)) is not None:
            stmt = stmt.where(cond)
        rows = await self.session.execute(
            stmt.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit)
        )
        total = await self.session.execute(select(func.count()).select_from(Document).where(*where))
        return [DocumentWithCount(d, int(n)) for d, n in rows.all()], int(total.scalar_one())

    async def batch_documents(self, batch_id: uuid.UUID) -> list[DocumentWithCount]:
        rows = await self.session.execute(
            select(Document, _chunk_count())
            .where(Document.batch_id == batch_id)
            .order_by(Document.batch_position, Document.created_at)
        )
        return [DocumentWithCount(d, int(n)) for d, n in rows.all()]

    async def set_status(
        self,
        document_id: uuid.UUID,
        status: DocumentStatus,
        *,
        error: str | None = None,
        title: str | None = None,
    ) -> None:
        values: dict[str, object] = {"status": status.value, "error": error}
        if title is not None:
            values["title"] = title
        await self.session.execute(
            update(Document).where(Document.id == document_id).values(**values)
        )

    async def hold_for_review(self, document_id: uuid.UUID, review: dict[str, object]) -> None:
        await self.session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(status=DocumentStatus.pending_verification.value, error=None, review=review)
        )

    async def set_review(self, document_id: uuid.UUID, review: dict[str, object]) -> None:
        await self.session.execute(
            update(Document).where(Document.id == document_id).values(review=review)
        )

    async def replace_chunks(self, document_id: uuid.UUID, chunks: Sequence[Chunk]) -> None:
        """Delete the document's chunks and insert the new ones. Runs in the caller's
        transaction, so a failure leaves the old chunks in place (AC-15)."""
        await self.session.execute(delete(Chunk).where(Chunk.document_id == document_id))
        self.session.add_all(chunks)
        await self.session.flush()

    async def mark_stale_for_reindex(self, model: str) -> list[uuid.UUID]:
        """Indexed documents with chunks from another embedding model go back to pending
        (ADR 0014). Their chunks stay, for BM25, until the new ones replace them."""
        stale = (
            select(Chunk.id)
            .where(Chunk.document_id == Document.id, Chunk.embedding_model != model)
            .exists()
        )
        result = await self.session.execute(
            update(Document)
            .where(Document.status == DocumentStatus.indexed.value, stale)
            .values(status=DocumentStatus.pending.value)
            .returning(Document.id)
        )
        return list(result.scalars().all())

    async def reset_processing_to_pending(self) -> list[uuid.UUID]:
        """Startup recovery (AC-18): documents left mid-processing go back to pending."""
        result = await self.session.execute(
            update(Document)
            .where(Document.status == DocumentStatus.processing.value)
            .values(status=DocumentStatus.pending.value)
            .returning(Document.id)
        )
        reset = list(result.scalars().all())
        pending = await self.session.execute(
            select(Document.id).where(Document.status == DocumentStatus.pending.value)
        )
        return list({*reset, *pending.scalars().all()})


def _chunk_count() -> ColumnElement[int]:
    return (
        select(func.count())
        .select_from(Chunk)
        .where(Chunk.document_id == Document.id)
        .correlate(Document)
        .scalar_subquery()
    )


class ResourceRepository:
    """Every document in the portal, for admins (spec 016 AC-24). Never used for students."""

    def __init__(self, session: AsyncSession):
        self.session = session

    def _base(self, f: ResourceFilters, *, with_status: bool = True):  # type: ignore[no-untyped-def]  # a Select over several entities
        school_id = func.coalesce(SchoolClass.school_id, User.school_id)
        stmt = (
            select(
                Document,
                _chunk_count(),
                User.email,
                User.role,
                School.name,
                GradeLevel.name,
                UploadBatch.name,
            )
            .join(User, User.id == Document.owner_id)
            .outerjoin(SchoolClass, SchoolClass.id == Document.class_id)
            .outerjoin(GradeLevel, GradeLevel.id == SchoolClass.grade_level_id)
            .outerjoin(School, School.id == school_id)
            .outerjoin(UploadBatch, UploadBatch.id == Document.batch_id)
        )
        where: list[ColumnElement[bool]] = []
        if with_status and f.status:
            where.append(Document.status.in_(RESOURCE_STATUS[f.status]))
        if f.uploader and f.uploader.strip():
            where.append(User.email.like(_like(f.uploader), escape="\\"))
        if f.school_id:
            where.append(school_id == f.school_id)
        if f.class_id:
            where.append(Document.class_id == f.class_id)
        if f.date_from:
            where.append(Document.created_at >= datetime.combine(f.date_from, time.min))
        if f.date_to:
            next_day = datetime.combine(f.date_to + timedelta(days=1), time.min)
            where.append(Document.created_at < next_day)
        if f.q and f.q.strip():
            pattern = _like(f.q)
            where.append(
                or_(
                    func.lower(Document.filename).like(pattern, escape="\\"),
                    func.lower(func.coalesce(Document.title, "")).like(pattern, escape="\\"),
                )
            )
        return stmt.where(*where), where

    async def page(
        self, f: ResourceFilters, after: tuple[object, ...] | None, limit: int
    ) -> tuple[list[ResourceRow], int]:
        stmt, _ = self._base(f)
        if (cond := after_key([Document.created_at, Document.id], after)) is not None:
            stmt = stmt.where(cond)
        rows = await self.session.execute(
            stmt.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit)
        )
        items = [
            ResourceRow(doc, int(n), email, role, school, grade, batch)
            for doc, n, email, role, school, grade, batch in rows.all()
        ]
        count_stmt, _ = self._base(f)
        total = await self.session.execute(
            select(func.count()).select_from(count_stmt.with_only_columns(Document.id).subquery())
        )
        return items, int(total.scalar_one())

    async def summary(self, f: ResourceFilters) -> dict[str, int]:
        """Count per page status, for the same filters except status."""
        stmt, _ = self._base(f, with_status=False)
        sub = stmt.with_only_columns(Document.status).subquery()
        rows = await self.session.execute(select(sub.c.status, func.count()).group_by(sub.c.status))
        by_status = {str(status): int(n) for status, n in rows.all()}
        return {
            key: sum(by_status.get(s, 0) for s in statuses)
            for key, statuses in RESOURCE_STATUS.items()
        }

    async def get(self, document_id: uuid.UUID) -> ResourceRow | None:
        stmt, _ = self._base(ResourceFilters())
        row = (await self.session.execute(stmt.where(Document.id == document_id))).first()
        if row is None:
            return None
        doc, n, email, role, school, grade, batch = row
        return ResourceRow(doc, int(n), email, role, school, grade, batch)
