import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.db.models import Document, DocumentStatus


class ReviewOut(BaseModel):
    """What the content review found (ADR 0021), and the admin's decision if there was one."""

    categories: list[str]
    reason: str | None
    decision: str | None
    note: str | None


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
    class_id: uuid.UUID | None = None
    batch_id: uuid.UUID | None = None
    review: ReviewOut | None = None


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int


class SearchableOut(BaseModel):
    """Ready documents a question searches: personal uploads and class materials."""

    own: int
    class_materials: int
    total: int


class ChapterOut(BaseModel):
    """One ready file of a class: what people pick as a chapter (spec 017)."""

    id: uuid.UUID
    title: str
    subject: str | None


class ClassTopicsOut(BaseModel):
    class_id: uuid.UUID
    grade_name: str
    school_name: str
    chapters: list[ChapterOut]


class BatchOut(BaseModel):
    id: uuid.UUID
    class_id: uuid.UUID
    name: str
    subject: str | None
    uploaded_by: uuid.UUID | None
    uploader_email: str | None
    created_at: datetime
    counts: dict[str, int]
    total: int


class BatchUpdate(BaseModel):
    subject: str | None = Field(max_length=80)  # null or blank clears it


class BatchDetail(BatchOut):
    documents: list[DocumentOut]


class BatchFileResult(BaseModel):
    filename: str
    document: DocumentOut | None = None
    error: str | None = None
    existing_id: uuid.UUID | None = None
    note: str | None = None  # a retry, or content reused from a ready file (spec 019)


class BatchUploadOut(BaseModel):
    batch: BatchOut
    files: list[BatchFileResult]


def document_out(document: Document, chunk_count: int) -> DocumentOut:
    review = document.review or {}
    has_review = bool(review.get("flagged")) or document.review_decision is not None
    categories = review.get("categories")
    return DocumentOut(
        id=document.id,
        filename=document.filename,
        title=document.title,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        status=DocumentStatus(document.status),
        error=document.error,
        chunk_count=chunk_count,
        created_at=document.created_at,
        updated_at=document.updated_at,
        class_id=document.class_id,
        batch_id=document.batch_id,
        review=ReviewOut(
            categories=[str(c) for c in categories] if isinstance(categories, list) else [],
            reason=str(review["reason"]) if review.get("reason") else None,
            decision=document.review_decision,
            note=document.review_note,
        )
        if has_review
        else None,
    )
