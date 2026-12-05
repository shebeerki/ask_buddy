import uuid
from datetime import datetime

from pydantic import BaseModel

from app.db.models import DocumentStatus


class DocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    title: str | None
    mime_type: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int
