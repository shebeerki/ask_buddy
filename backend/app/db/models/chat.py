"""Chat sessions and their messages (spec 003)."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base, CreatedAtMixin, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.user import User


class MessageRole(StrEnum):
    user = "user"
    assistant = "assistant"


class MessageStatus(StrEnum):
    complete = "complete"
    interrupted = "interrupted"  # the client disconnected mid-stream; partial text kept
    failed = "failed"


class ChatSession(TimestampMixin, Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        # Chat history sidebar: "my sessions, most recently active first".
        Index("ix_chat_sessions_user_id_updated_at", "user_id", text("updated_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuidv7()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text, server_default="New chat")

    user: Mapped[User] = relationship(back_populates="chat_sessions")
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ChatMessage.id",
    )


_ROLES = ", ".join(f"'{r.value}'" for r in MessageRole)
_STATUSES = ", ".join(f"'{s.value}'" for s in MessageStatus)


class ChatMessage(CreatedAtMixin, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint(f"role IN ({_ROLES})", name="role_valid"),
        CheckConstraint(f"status IN ({_STATUSES})", name="status_valid"),
        # Loading a session in order. id is an identity, so it is the insertion order.
        Index("ix_chat_messages_session_id_id", "session_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    # Assistant messages: the chunks shown to the model, numbered as cited in `content`:
    # [{"n": 1, "chunk_id": 42, "document_id": "...", "filename": "...", "page": 3, ...}]
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    status: Mapped[str] = mapped_column(Text, server_default=MessageStatus.complete.value)

    session: Mapped[ChatSession] = relationship(back_populates="messages")
