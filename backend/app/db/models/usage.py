"""Token usage of every model call: chat answers and embeddings (spec 003)."""

from __future__ import annotations

import uuid
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base, CreatedAtMixin


class UsageKind(StrEnum):
    chat = "chat"  # Claude answer
    embed_query = "embed_query"  # embedding the user's question
    embed_document = "embed_document"  # embedding chunks during ingestion
    moderation = "moderation"  # content review of an upload (spec 016, ADR 0021)


_KINDS = ", ".join(f"'{k.value}'" for k in UsageKind)


class LlmUsage(CreatedAtMixin, Base):
    """One row per provider call. Rows outlive the user, session or document they refer to,
    so spend stays auditable: the foreign keys are SET NULL on delete."""

    __tablename__ = "llm_usage"
    __table_args__ = (
        CheckConstraint(f"kind IN ({_KINDS})", name="kind_valid"),
        Index("ix_llm_usage_user_id_created_at", "user_id", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="SET NULL")
    )
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL")
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)  # 'anthropic', 'voyage', 'fake'
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cache_creation_input_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cache_read_input_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    time_to_first_token_ms: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    stop_reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(Text)  # provider request id, for support
