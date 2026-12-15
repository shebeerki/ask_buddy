"""Schools, their classes, teachers' classes and upload batches (spec 016)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    Document,
    DocumentStatus,
    GradeLevel,
    School,
    SchoolClass,
    TeacherClass,
    UploadBatch,
    User,
    UserRole,
)
from app.db.repositories.pagination import after_key


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class ClassUsage:
    students: int
    documents: int


@dataclass(frozen=True)
class BatchWithCounts:
    batch: UploadBatch
    uploader_email: str | None
    counts: dict[str, int]


class SchoolRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # --- grade levels and schools

    async def grade_levels(self) -> list[GradeLevel]:
        rows = await self.session.execute(select(GradeLevel).order_by(GradeLevel.sort_order))
        return list(rows.scalars().all())

    async def grade_level_ids(self) -> set[int]:
        return {g.id for g in await self.grade_levels()}

    async def get_school(self, school_id: uuid.UUID) -> School | None:
        rows = await self.session.execute(
            select(School).where(School.id == school_id).options(selectinload(School.classes))
        )
        return rows.scalar_one_or_none()

    async def schools_named(self, name: str, emirate: str | None = None) -> list[School]:
        """Schools with this name, case ignored (the admin CLI looks schools up by name)."""
        stmt = select(School).where(func.lower(School.name) == name.strip().lower())
        if emirate is not None:
            stmt = stmt.where(School.emirate == emirate)
        rows = await self.session.execute(stmt.order_by(School.emirate))
        return list(rows.scalars().all())

    async def name_taken(
        self, name: str, emirate: str, *, except_id: uuid.UUID | None = None
    ) -> bool:
        stmt = select(School.id).where(
            func.lower(School.name) == name.strip().lower(), School.emirate == emirate
        )
        if except_id is not None:
            stmt = stmt.where(School.id != except_id)
        return (await self.session.execute(stmt.limit(1))).first() is not None

    async def list_schools(
        self, q: str | None, after: tuple[object, ...] | None, limit: int
    ) -> tuple[list[School], int]:
        """Alphabetical by name, then id."""
        where = []
        if q and q.strip():
            where.append(School.name.ilike(f"%{_escape_like(q.strip())}%", escape="\\"))
        stmt = select(School).where(*where).options(selectinload(School.classes))
        if after is not None:
            name, sid = after
            stmt = stmt.where(tuple_(School.name, School.id) > tuple_(str(name), sid))
        rows = await self.session.execute(stmt.order_by(School.name, School.id).limit(limit))
        total = await self.session.execute(select(func.count()).select_from(School).where(*where))
        return list(rows.scalars().all()), int(total.scalar_one())

    # --- classes

    async def get_class(self, class_id: uuid.UUID) -> SchoolClass | None:
        rows = await self.session.execute(
            select(SchoolClass)
            .where(SchoolClass.id == class_id)
            .options(selectinload(SchoolClass.school))
        )
        return rows.scalar_one_or_none()

    async def classes_of_school(self, school_id: uuid.UUID) -> list[SchoolClass]:
        rows = await self.session.execute(
            select(SchoolClass)
            .join(GradeLevel)
            .where(SchoolClass.school_id == school_id)
            .order_by(GradeLevel.sort_order)
        )
        return list(rows.scalars().all())

    async def classes_by_ids(self, class_ids: Sequence[uuid.UUID]) -> list[SchoolClass]:
        if not class_ids:
            return []
        rows = await self.session.execute(
            select(SchoolClass)
            .where(SchoolClass.id.in_(class_ids))
            .options(selectinload(SchoolClass.school))
        )
        return list(rows.scalars().all())

    async def add_class(self, school_id: uuid.UUID, grade_level_id: int) -> None:
        self.session.add(SchoolClass(school_id=school_id, grade_level_id=grade_level_id))

    async def class_usage(self, class_id: uuid.UUID) -> ClassUsage:
        students = await self.session.execute(
            select(func.count()).select_from(User).where(User.class_id == class_id)
        )
        documents = await self.session.execute(
            select(func.count()).select_from(Document).where(Document.class_id == class_id)
        )
        return ClassUsage(int(students.scalar_one()), int(documents.scalar_one()))

    async def remove_class(self, class_id: uuid.UUID) -> None:
        # Batches only exist with documents, which block this; an empty batch goes with it.
        await self.session.execute(delete(UploadBatch).where(UploadBatch.class_id == class_id))
        await self.session.execute(delete(SchoolClass).where(SchoolClass.id == class_id))

    # --- teachers

    async def teacher_class_ids(self, teacher_id: uuid.UUID) -> list[uuid.UUID]:
        rows = await self.session.execute(
            select(TeacherClass.class_id).where(TeacherClass.teacher_id == teacher_id)
        )
        return list(rows.scalars().all())

    async def teaches(self, teacher_id: uuid.UUID, class_id: uuid.UUID) -> bool:
        rows = await self.session.execute(
            select(TeacherClass.class_id).where(
                TeacherClass.teacher_id == teacher_id, TeacherClass.class_id == class_id
            )
        )
        return rows.first() is not None

    async def add_teacher(
        self, teacher_id: uuid.UUID, class_id: uuid.UUID, assigned_by: uuid.UUID | None
    ) -> None:
        await self.session.execute(
            insert(TeacherClass)
            .values(teacher_id=teacher_id, class_id=class_id, assigned_by=assigned_by)
            .on_conflict_do_nothing()
        )

    async def remove_teacher(self, teacher_id: uuid.UUID, class_id: uuid.UUID) -> None:
        await self.session.execute(
            delete(TeacherClass).where(
                TeacherClass.teacher_id == teacher_id, TeacherClass.class_id == class_id
            )
        )

    async def approved_teacher_ids(self, class_id: uuid.UUID) -> list[uuid.UUID]:
        rows = await self.session.execute(
            select(User.id)
            .join(TeacherClass, TeacherClass.teacher_id == User.id)
            .where(
                TeacherClass.class_id == class_id,
                User.role == UserRole.teacher.value,
                User.status == "approved",
                User.is_active,
            )
        )
        return list(rows.scalars().all())

    async def all_classes(self) -> list[SchoolClass]:
        rows = await self.session.execute(
            select(SchoolClass)
            .join(School)
            .join(GradeLevel)
            .options(selectinload(SchoolClass.school))
            .order_by(School.name, GradeLevel.sort_order)
        )
        return list(rows.scalars().all())

    # --- batches

    async def create_batch(
        self, class_id: uuid.UUID, uploaded_by: uuid.UUID, name: str, subject: str | None = None
    ) -> UploadBatch:
        batch = UploadBatch(class_id=class_id, uploaded_by=uploaded_by, name=name, subject=subject)
        self.session.add(batch)
        await self.session.flush()
        await self.session.refresh(batch)
        return batch

    async def subject_for(self, class_id: uuid.UUID, subject: str | None) -> str | None:
        """The subject to store: spaces tidied, and spelled as the class already spells it, so
        "science" and "Science" stay one subject (spec 017 AC-1). None when blank."""
        wanted = " ".join((subject or "").split())
        if not wanted:
            return None
        existing = await self.session.execute(
            select(UploadBatch.subject)
            .where(
                UploadBatch.class_id == class_id,
                func.lower(UploadBatch.subject) == func.lower(wanted),
            )
            .order_by(UploadBatch.created_at, UploadBatch.id)
            .limit(1)
        )
        return existing.scalar_one_or_none() or wanted

    async def get_batch(self, batch_id: uuid.UUID) -> UploadBatch | None:
        return await self.session.get(UploadBatch, batch_id)

    async def list_batches(
        self, class_id: uuid.UUID, after: tuple[object, ...] | None, limit: int
    ) -> list[BatchWithCounts]:
        """Newest first, each with its files counted per status."""
        stmt = (
            select(UploadBatch, User.email)
            .outerjoin(User, User.id == UploadBatch.uploaded_by)
            .where(UploadBatch.class_id == class_id)
        )
        if (cond := after_key([UploadBatch.created_at, UploadBatch.id], after)) is not None:
            stmt = stmt.where(cond)
        rows = (
            await self.session.execute(
                stmt.order_by(UploadBatch.created_at.desc(), UploadBatch.id.desc()).limit(limit)
            )
        ).all()
        counts = await self.batch_counts([b.id for b, _ in rows])
        return [BatchWithCounts(b, email, counts.get(b.id, {})) for b, email in rows]

    async def batch_counts(self, batch_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
        if not batch_ids:
            return {}
        rows = await self.session.execute(
            select(Document.batch_id, Document.status, func.count())
            .where(Document.batch_id.in_(batch_ids))
            .group_by(Document.batch_id, Document.status)
        )
        result: dict[uuid.UUID, dict[str, int]] = {}
        for batch_id, status, count in rows.all():
            if batch_id is None:
                continue
            result.setdefault(batch_id, {s.value: 0 for s in DocumentStatus})[status] = int(count)
        return result
