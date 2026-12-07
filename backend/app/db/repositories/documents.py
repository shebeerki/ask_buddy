"""Documents and their chunks. Every read is scoped to an owner (constitution rule 4)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Chunk, Document, DocumentStatus


@dataclass(frozen=True)
class DocumentWithCount:
    document: Document
    chunk_count: int


class DocumentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, document: Document) -> Document:
        self.session.add(document)
        await self.session.flush()
        await self.session.refresh(document)
        return document

    async def get(self, document_id: uuid.UUID) -> Document | None:
        return await self.session.get(Document, document_id)

    async def get_owned(self, owner_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        result = await self.session.execute(
            select(Document).where(Document.id == document_id, Document.owner_id == owner_id)
        )
        return result.scalar_one_or_none()

    async def lock_owned(self, owner_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        """The owner's document, row-locked until the transaction ends (replace, delete)."""
        result = await self.session.execute(
            select(Document)
            .where(Document.id == document_id, Document.owner_id == owner_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def lock_content_hash(self, document_id: uuid.UUID) -> str | None:
        """Ingestion: lock the row and read which file version it holds (None if deleted)."""
        result = await self.session.execute(
            select(Document.content_hash).where(Document.id == document_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def delete(self, document_id: uuid.UUID) -> None:
        """Delete the row; chunks go with it (ON DELETE CASCADE). embedding_cache stays."""
        await self.session.execute(delete(Document).where(Document.id == document_id))

    async def delete_chunks(self, document_id: uuid.UUID) -> None:
        await self.session.execute(delete(Chunk).where(Chunk.document_id == document_id))

    async def status_counts(self, owner_id: uuid.UUID) -> dict[str, int]:
        """How many of the owner's documents are in each status."""
        rows = await self.session.execute(
            select(Document.status, func.count())
            .where(Document.owner_id == owner_id)
            .group_by(Document.status)
        )
        return {str(status): int(count) for status, count in rows.all()}

    async def get_by_hash(self, owner_id: uuid.UUID, content_hash: str) -> Document | None:
        result = await self.session.execute(
            select(Document).where(
                Document.owner_id == owner_id, Document.content_hash == content_hash
            )
        )
        return result.scalar_one_or_none()

    async def chunk_count(self, document_id: uuid.UUID) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Chunk).where(Chunk.document_id == document_id)
        )
        return int(result.scalar_one())

    async def list_with_counts(
        self, owner_id: uuid.UUID, limit: int, offset: int
    ) -> tuple[list[DocumentWithCount], int]:
        counts = (
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == Document.id)
            .correlate(Document)
            .scalar_subquery()
        )
        rows = await self.session.execute(
            select(Document, counts)
            .where(Document.owner_id == owner_id)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        total = await self.session.execute(
            select(func.count()).select_from(Document).where(Document.owner_id == owner_id)
        )
        items = [DocumentWithCount(doc, int(count)) for doc, count in rows.all()]
        return items, int(total.scalar_one())

    async def set_status(
        self,
        document_id: uuid.UUID,
        status: DocumentStatus,
        *,
        error: str | None = None,
        title: str | None = None,
    ) -> None:
        values: dict[str, object] = {"status": status.value, "error": error}
        if title is not None:
            values["title"] = title
        await self.session.execute(
            update(Document).where(Document.id == document_id).values(**values)
        )

    async def replace_chunks(self, document_id: uuid.UUID, chunks: Sequence[Chunk]) -> None:
        """Delete the document's chunks and insert the new ones. Runs in the caller's
        transaction, so a failure leaves the old chunks in place (AC-15)."""
        await self.session.execute(delete(Chunk).where(Chunk.document_id == document_id))
        self.session.add_all(chunks)
        await self.session.flush()

    async def mark_stale_for_reindex(self, model: str) -> list[uuid.UUID]:
        """Indexed documents with chunks from another embedding model go back to pending
        (ADR 0014). Their chunks stay, for BM25, until the new ones replace them."""
        stale = (
            select(Chunk.id)
            .where(Chunk.document_id == Document.id, Chunk.embedding_model != model)
            .exists()
        )
        result = await self.session.execute(
            update(Document)
            .where(Document.status == DocumentStatus.indexed.value, stale)
            .values(status=DocumentStatus.pending.value)
            .returning(Document.id)
        )
        return list(result.scalars().all())

    async def reset_processing_to_pending(self) -> list[uuid.UUID]:
        """Startup recovery (AC-18): documents left mid-processing go back to pending."""
        result = await self.session.execute(
            update(Document)
            .where(Document.status == DocumentStatus.processing.value)
            .values(status=DocumentStatus.pending.value)
            .returning(Document.id)
        )
        reset = list(result.scalars().all())
        pending = await self.session.execute(
            select(Document.id).where(Document.status == DocumentStatus.pending.value)
        )
        return list({*reset, *pending.scalars().all()})
