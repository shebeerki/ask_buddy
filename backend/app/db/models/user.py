"""Users: email/password and Google sign-in (spec 003), with a role and an approval status
(spec 016, ADR 0019)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.chat import ChatSession
    from app.db.models.document import Document


class UserRole(StrEnum):
    admin = "admin"  # made by hand (app/cli.py), never through the API
    teacher = "teacher"  # activated by an admin
    student = "student"  # activated by a teacher of their class (or an admin)


class UserStatus(StrEnum):
    incomplete = "incomplete"  # Google sign-in that hasn't chosen role, school and class yet
    pending = "pending"  # waiting for approval
    approved = "approved"
    rejected = "rejected"


_ROLES = ", ".join(f"'{r.value}'" for r in UserRole)
_STATUSES = ", ".join(f"'{s.value}'" for s in UserStatus)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        # Every account can sign in some way: a password, Google, or both.
        CheckConstraint(
            "hashed_password IS NOT NULL OR google_sub IS NOT NULL", name="has_credential"
        ),
        CheckConstraint(f"role IN ({_ROLES})", name="role_valid"),
        CheckConstraint(f"status IN ({_STATUSES})", name="status_valid"),
        # Only students have a class; teachers' classes are in teacher_classes.
        CheckConstraint("role = 'student' OR class_id IS NULL", name="class_only_for_students"),
        # A student's class is one of their own school's classes (ADR 0019).
        ForeignKeyConstraint(
            ["class_id", "school_id"],
            ["school_classes.id", "school_classes.school_id"],
            name="fk_users_class_id_school_classes",
            ondelete="RESTRICT",
        ),
        # Approval queues and the admin user list: newest first within a status and role.
        Index(
            "ix_users_status_role_created_at_id",
            "status",
            "role",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index("ix_users_class_id", "class_id"),
        Index("ix_users_school_id", "school_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuidv7()")
    )
    email: Mapped[str] = mapped_column(Text, unique=True)  # stored lower-cased
    full_name: Mapped[str | None] = mapped_column(Text)
    hashed_password: Mapped[str | None] = mapped_column(Text)  # NULL for Google-only accounts
    google_sub: Mapped[str | None] = mapped_column(Text, unique=True)  # Google account id
    avatar_url: Mapped[str | None] = mapped_column(Text)
    # Matched against chunks.access_level in SQL (constitution rule 4).
    access_level: Mapped[str] = mapped_column(Text, server_default="all")
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    is_superuser: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))

    role: Mapped[str] = mapped_column(Text, server_default=UserRole.student.value)
    status: Mapped[str] = mapped_column(Text, server_default=UserStatus.pending.value)
    school_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT")
    )
    class_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)

    documents: Mapped[list[Document]] = relationship(
        back_populates="owner", passive_deletes=True, foreign_keys="Document.owner_id"
    )
    chat_sessions: Mapped[list[ChatSession]] = relationship(
        back_populates="user", passive_deletes=True
    )

    @property
    def is_approved(self) -> bool:
        return self.status == UserStatus.approved.value
