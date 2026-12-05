"""Uploaded documents, owned by one user (specs 002 and 003)."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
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


_STATUS_VALUES = ", ".join(f"'{s.value}'" for s in DocumentStatus)


class Document(TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_valid"),
        # Duplicate check (AC-17) is per user: two users may upload the same file.
        UniqueConstraint("owner_id", "content_hash"),
        # "My documents, newest first". Also serves lookups by owner_id.
        Index("ix_documents_owner_id_created_at", "owner_id", text("created_at DESC")),
        # Startup recovery (AC-18) looks for documents left in 'processing'.
        Index("ix_documents_status", "status"),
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

    owner: Mapped[User] = relationship(back_populates="documents")
    chunks: Mapped[list[Chunk]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Chunk.chunk_index",
    )
