"""Uploaded documents, owned by one user (specs 002 and 003)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.chunk import Chunk
    from app.db.models.user import User


class DocumentStatus(StrEnum):
    pending = "pending"
    processing = "processing"
    indexed = "indexed"
    failed = "failed"
    # Held by the content review (spec 016, ADR 0021): no chunks until an admin approves.
    pending_verification = "pending_verification"
    rejected = "rejected"  # an admin decided it is unsuitable


class ReviewDecision(StrEnum):
    approved = "approved"
    rejected = "rejected"


_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in DocumentStatus)


class Document(TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        CheckConstraint(
            "review_decision IS NULL OR review_decision IN ('approved', 'rejected')",
            name="review_decision_valid",
        ),
        # Duplicate check (spec 002 AC-17) is per user, class and file name: two users may
        # upload the same file, a teacher may give one file to two classes (ADR 0020), and the
        # same content under another name is a separate file (spec 019, ADR 0025).
        Index(
            "uq_documents_owner_class_hash_filename",
            "owner_id",
            "class_id",
            "content_hash",
            text("lower(filename)"),
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
        # "My documents, newest first". Also serves lookups by owner_id.
        Index("ix_documents_owner_id_created_at", "owner_id", text("created_at DESC")),
        # Startup recovery (AC-18) looks for documents left in 'processing'.
        Index("ix_documents_status", "status"),
        # Admin resources page (spec 016 AC-24): newest first, optionally within a status.
        Index("ix_documents_created_at_id", text("created_at DESC"), text("id DESC")),
        Index(
            "ix_documents_status_created_at_id", "status", text("created_at DESC"), text("id DESC")
        ),
        Index("ix_documents_class_id_status", "class_id", "status"),
        Index("ix_documents_batch_id", "batch_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuidv7()")
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(Text)  # original name, display only
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_path: Mapped[str] = mapped_column(Text)  # '<UPLOAD_DIR>/<id>.<ext>'
    content_hash: Mapped[str] = mapped_column(Text)  # sha256 of the file (AC-17)
    title: Mapped[str | None] = mapped_column(Text)  # set after parsing
    doc_type: Mapped[str] = mapped_column(Text, server_default="upload")
    trust_level: Mapped[str] = mapped_column(Text, server_default="user_upload")
    access_level: Mapped[str] = mapped_column(Text, server_default="all")
    status: Mapped[str] = mapped_column(Text, server_default=DocumentStatus.pending.value)
    error: Mapped[str | None] = mapped_column(Text)
    # Class materials (spec 016): searched by the class's students and teachers (ADR 0020).
    class_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("school_classes.id", ondelete="RESTRICT")
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("upload_batches.id", ondelete="SET NULL")
    )
    batch_position: Mapped[int | None] = mapped_column(Integer)
    # Content review (ADR 0021): what the check found, and an admin's decision on a held file.
    review: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    review_decision: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)

    owner: Mapped[User] = relationship(back_populates="documents", foreign_keys=[owner_id])
    chunks: Mapped[list[Chunk]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Chunk.chunk_index",
    )
