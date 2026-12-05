"""Users: email/password and Google sign-in (spec 003)."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.chat import ChatSession
    from app.db.models.document import Document


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        # Every account can sign in some way: a password, Google, or both.
        CheckConstraint(
            "hashed_password IS NOT NULL OR google_sub IS NOT NULL", name="has_credential"
        ),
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

    documents: Mapped[list[Document]] = relationship(back_populates="owner", passive_deletes=True)
    chat_sessions: Mapped[list[ChatSession]] = relationship(
        back_populates="user", passive_deletes=True
    )
