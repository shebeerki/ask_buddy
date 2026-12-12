"""Schools, the grades they run (classes), teachers' classes and bulk-upload batches (spec 016).

A class is one grade at one school. Students point at their class from `users.class_id` with a
composite foreign key that pins it to their own school (ADR 0019); teachers have `teacher_classes`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base, CreatedAtMixin, TimestampMixin

EMIRATES = (
    "Abu Dhabi",
    "Dubai",
    "Sharjah",
    "Ajman",
    "Umm Al Quwain",
    "Ras Al Khaimah",
    "Fujairah",
)

# (id, code, name). Pre-KG to the last school year before university; Grade 13 is Year 13 in
# British-curriculum schools. Seeded by migration 0002; ids are stable.
GRADE_LEVELS: tuple[tuple[int, str, str], ...] = (
    (1, "pre_kg", "Pre-KG"),
    (2, "kg1", "KG 1"),
    (3, "kg2", "KG 2"),
    *((3 + n, f"g{n}", f"Grade {n}") for n in range(1, 14)),
)

_EMIRATE_VALUES = ", ".join(f"'{e}'" for e in EMIRATES)


class GradeLevel(Base):
    __tablename__ = "grade_levels"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(SmallInteger)


class School(TimestampMixin, Base):
    __tablename__ = "schools"
    __table_args__ = (
        CheckConstraint(f"emirate IN ({_EMIRATE_VALUES})", name="emirate_valid"),
        # AC-9: a name is unique within an emirate, ignoring case.
        Index("uq_schools_lower_name_emirate", func.lower(text("name")), "emirate", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuidv7()")
    )
    name: Mapped[str] = mapped_column(Text)
    emirate: Mapped[str] = mapped_column(Text)
    curriculum: Mapped[str | None] = mapped_column(Text)
    # use_alter: users.school_id points back here, so the two tables form a cycle.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True)
    )

    classes: Mapped[list[SchoolClass]] = relationship(
        back_populates="school", order_by="SchoolClass.grade_level_id"
    )


class SchoolClass(CreatedAtMixin, Base):
    __tablename__ = "school_classes"
    __table_args__ = (
        UniqueConstraint("school_id", "grade_level_id"),
        # Target of the composite FK users (class_id, school_id): a student's class is always
        # one of their school's classes.
        UniqueConstraint("id", "school_id", name="uq_school_classes_id_school_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuidv7()")
    )
    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id", ondelete="RESTRICT"))
    grade_level_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("grade_levels.id", ondelete="RESTRICT")
    )

    school: Mapped[School] = relationship(back_populates="classes")
    grade_level: Mapped[GradeLevel] = relationship(lazy="joined")


class TeacherClass(CreatedAtMixin, Base):
    __tablename__ = "teacher_classes"
    __table_args__ = (Index("ix_teacher_classes_class_id", "class_id"),)

    teacher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("school_classes.id", ondelete="CASCADE"), primary_key=True
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class UploadBatch(CreatedAtMixin, Base):
    """One bulk upload of class materials (AC-13, AC-14)."""

    __tablename__ = "upload_batches"
    __table_args__ = (
        Index(
            "ix_upload_batches_class_id_created_at_id",
            "class_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuidv7()")
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("school_classes.id", ondelete="RESTRICT")
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)  # what it is for (spec 017, ADR 0022)
