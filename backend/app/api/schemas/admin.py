import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.api.schemas.documents import DocumentOut


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=500)


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    status: str
    school_id: uuid.UUID | None
    school_name: str | None
    class_id: uuid.UUID | None
    class_name: str | None
    teacher_classes: list[str]  # "Grade 5 · School" labels
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime


class ResourceOut(DocumentOut):
    """A document as the admin resources page shows it (spec 016 AC-24)."""

    owner_id: uuid.UUID
    uploader_email: str
    uploader_role: str
    school_name: str | None
    class_name: str | None
    batch_name: str | None
    review_note: str | None
    reviewed_at: datetime | None


class ResourceSummary(BaseModel):
    counts: dict[str, int]


ResourceStatusFilter = Literal[
    "pending_verification", "successful", "rejected", "failed", "processing"
]
