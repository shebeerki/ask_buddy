import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import MessageRole, MessageStatus


class ChatSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ChatSessionList(BaseModel):
    items: list[ChatSessionOut]
    total: int


class ChatSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class ChatSessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: MessageRole
    content: str
    sources: list[dict[str, Any]]
    status: MessageStatus
    created_at: datetime


class ChatSessionDetail(ChatSessionOut):
    messages: list[ChatMessageOut]


class TopicIn(BaseModel):
    """Narrow one question to a class, a subject and/or one file; all optional (spec 017)."""

    class_id: uuid.UUID | None = None
    subject: str | None = Field(default=None, max_length=80)
    document_id: uuid.UUID | None = None


class ChatMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    topic: TopicIn | None = None


class UsageTotalOut(BaseModel):
    kind: str
    model: str
    calls: int
    input_tokens: int  # uncached input only; total input = this + cache read + cache write
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int
