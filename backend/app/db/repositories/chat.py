"""Chat sessions and messages, always scoped to their user."""

import uuid
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChatMessage, ChatSession, MessageRole, MessageStatus


class ChatRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_session(self, user_id: uuid.UUID, title: str) -> ChatSession:
        chat = ChatSession(user_id=user_id, title=title)
        self.session.add(chat)
        await self.session.flush()
        await self.session.refresh(chat)
        return chat

    async def get_session(self, user_id: uuid.UUID, session_id: uuid.UUID) -> ChatSession | None:
        result = await self.session.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def list_sessions(
        self, user_id: uuid.UUID, limit: int, offset: int
    ) -> tuple[list[ChatSession], int]:
        rows = await self.session.execute(
            select(ChatSession)
            .where(ChatSession.user_id == user_id)
            .order_by(ChatSession.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        total = await self.session.execute(
            select(func.count()).select_from(ChatSession).where(ChatSession.user_id == user_id)
        )
        return list(rows.scalars().all()), int(total.scalar_one())

    async def rename_session(self, chat: ChatSession, title: str) -> None:
        chat.title = title
        await self.session.flush()

    async def delete_session(self, user_id: uuid.UUID, session_id: uuid.UUID) -> bool:
        result = await self.session.execute(
            delete(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]  # CursorResult

    async def touch_session(self, session_id: uuid.UUID) -> None:
        await self.session.execute(
            update(ChatSession).where(ChatSession.id == session_id).values(updated_at=func.now())
        )

    async def messages(self, session_id: uuid.UUID) -> list[ChatMessage]:
        rows = await self.session.execute(
            select(ChatMessage).where(ChatMessage.session_id == session_id).order_by(ChatMessage.id)
        )
        return list(rows.scalars().all())

    async def count_context_messages(self, session_id: uuid.UUID) -> int:
        """How many messages can be context (everything but failed answers)."""
        result = await self.session.execute(
            select(func.count())
            .select_from(ChatMessage)
            .where(
                ChatMessage.session_id == session_id,
                ChatMessage.status != MessageStatus.failed.value,
            )
        )
        return int(result.scalar_one())

    async def context_messages(self, session_id: uuid.UUID, offset: int) -> list[ChatMessage]:
        """Context messages from `offset` on, oldest first (spec 007: the batch-trimmed window)."""
        rows = await self.session.execute(
            select(ChatMessage)
            .where(
                ChatMessage.session_id == session_id,
                ChatMessage.status != MessageStatus.failed.value,
            )
            .order_by(ChatMessage.id)
            .offset(offset)
        )
        return list(rows.scalars().all())

    async def add_message(
        self,
        session_id: uuid.UUID,
        role: MessageRole,
        content: str,
        *,
        sources: list[dict[str, Any]] | None = None,
        status: MessageStatus = MessageStatus.complete,
    ) -> ChatMessage:
        message = ChatMessage(
            session_id=session_id,
            role=role.value,
            content=content,
            sources=sources or [],
            status=status.value,
        )
        self.session.add(message)
        await self.session.flush()
        await self.session.refresh(message)
        return message
