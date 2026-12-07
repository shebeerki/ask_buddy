"""Upload processing: parse, chunk, embed (through the cache), store (spec 002, ADR 0001).

Runs in the API process as a background task. Each step opens its own short transaction so
that vectors already paid for are kept even if a later step fails. Every status change is
published to the owner's notification stream (spec 004), after it is committed.

A document can be replaced or deleted while it is being processed (spec 005). The run then
finishes as "superseded": it stores nothing and reports nothing, because the result would
describe a file that no longer exists. The vectors it already cached are kept.
"""

import asyncio
import hashlib
import logging
import time
import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.db.models import Chunk, Document, DocumentStatus, LlmUsage, UsageKind
from app.db.repositories.documents import DocumentRepository
from app.db.repositories.embedding_cache import EmbeddingCacheRepository
from app.db.repositories.usage import UsageRepository
from app.db.session import SessionFactory
from app.ingestion.chunker import ChunkDraft, chunk_document
from app.ingestion.parsers import NoTextError, UnsupportedFileError, parse
from app.llm.embeddings import Embedder, EmbeddingError
from app.notifications.service import Notifier, document_event, get_notifier

logger = logging.getLogger(__name__)

# At most this many documents are processed at once; the rest wait their turn.
_slots = asyncio.Semaphore(2)
_running: set[asyncio.Task[None]] = set()


class SupersededError(Exception):
    """The document was replaced or deleted while this run was working on it."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class IngestionService:
    def __init__(
        self,
        embedder: Embedder,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        notifier: Notifier | None = None,
    ):
        self.embedder = embedder
        self.session_factory = session_factory or SessionFactory
        self.notifier = notifier or get_notifier()

    def schedule(self, document_id: uuid.UUID) -> None:
        """Start processing without waiting (used at startup for AC-18 recovery)."""
        task = asyncio.create_task(self.process(document_id))
        _running.add(task)
        task.add_done_callback(_running.discard)

    async def process(self, document_id: uuid.UUID) -> None:
        async with _slots:
            started = time.perf_counter()
            document: Document | None = None
            try:
                document = await self._start(document_id)
                if document is None:
                    return
                drafts = await self._parse_and_chunk(document)
                vectors = await self._embed(document, drafts)
                await self._store(document, drafts, vectors)
                logger.info(
                    "document indexed",
                    extra={
                        "document_id": str(document_id),
                        "chunk_count": len(drafts),
                        "duration_ms": int((time.perf_counter() - started) * 1000),
                    },
                )
            except SupersededError:
                logger.info("document superseded", extra={"document_id": str(document_id)})
            except Exception as exc:
                await self._fail(document_id, exc, document.content_hash if document else None)

    async def _start(self, document_id: uuid.UUID) -> Document | None:
        async with self.session_factory() as session, session.begin():
            repo = DocumentRepository(session)
            document = await repo.get(document_id)
            # Only pending documents: a run already under way, or finished, is never repeated.
            if document is None or document.status != DocumentStatus.pending.value:
                return None
            await repo.set_status(document_id, DocumentStatus.processing)
        await self.notifier.publish(
            document.owner_id,
            document_event(
                document_id=document.id,
                filename=document.filename,
                status=DocumentStatus.processing.value,
            ),
        )
        return document

    async def _parse_and_chunk(self, document: Document) -> list[ChunkDraft]:
        path = Path(document.storage_path)
        step = time.perf_counter()
        parsed = await asyncio.to_thread(
            parse, path, path.suffix.lower(), Path(document.filename).stem
        )
        drafts = chunk_document(parsed)
        if not drafts:
            raise NoTextError("No text found")
        logger.info(
            "document chunked",
            extra={
                "document_id": str(document.id),
                "step": "parse+chunk",
                "duration_ms": int((time.perf_counter() - step) * 1000),
                "chunk_count": len(drafts),
            },
        )
        return drafts

    async def _embed(self, document: Document, drafts: list[ChunkDraft]) -> list[list[float]]:
        model = self.embedder.model
        hashes = [sha256_text(d.embedding_input) for d in drafts]
        async with self.session_factory() as session, session.begin():
            cached = await EmbeddingCacheRepository(session).get_many(model, hashes)

        # Unique texts that are not cached yet, in a stable order.
        missing: dict[str, str] = {}
        for h, d in zip(hashes, drafts, strict=True):
            if h not in cached and h not in missing:
                missing[h] = d.embedding_input

        items = list(missing.items())
        batch_size = settings.EMBEDDING_BATCH_SIZE
        for start in range(0, len(items), batch_size):
            batch = items[start : start + batch_size]
            step = time.perf_counter()
            result = await self.embedder.embed([t for _, t in batch], "document")
            new = {h: v for (h, _), v in zip(batch, result.vectors, strict=True)}
            # Commit each batch right away, so a later failure doesn't lose it (ADR 0001).
            async with self.session_factory() as session, session.begin():
                await EmbeddingCacheRepository(session).put_many(model, new)
                await UsageRepository(session).record(
                    LlmUsage(
                        user_id=document.owner_id,
                        document_id=document.id,
                        kind=UsageKind.embed_document.value,
                        provider=self.embedder.provider,
                        model=model,
                        input_tokens=result.tokens,
                        duration_ms=int((time.perf_counter() - step) * 1000),
                    )
                )
            cached.update(new)

        logger.info(
            "document embedded",
            extra={
                "document_id": str(document.id),
                "step": "embed",
                "cache_hits": len(drafts) - len(missing),
                "embedded": len(missing),
            },
        )
        return [cached[h] for h in hashes]

    async def _store(
        self, document: Document, drafts: list[ChunkDraft], vectors: list[list[float]]
    ) -> None:
        chunks = [
            Chunk(
                document_id=document.id,
                owner_id=document.owner_id,
                chunk_index=d.chunk_index,
                title=d.title,
                heading_path=d.heading_path,
                content=d.content,
                token_count=d.token_count,
                page_number=d.page_number,
                doc_type=document.doc_type,
                access_level=document.access_level,
                embedding=v,
                embedding_model=self.embedder.model,
                content_hash=sha256_text(d.embedding_input),
            )
            for d, v in zip(drafts, vectors, strict=True)
        ]
        # One transaction: either every chunk and the 'indexed' status, or nothing (AC-15).
        async with self.session_factory() as session, session.begin():
            repo = DocumentRepository(session)
            # Locked: a replace or delete either finished before this check or waits for it.
            if await repo.lock_content_hash(document.id) != document.content_hash:
                raise SupersededError
            await repo.replace_chunks(document.id, chunks)
            await repo.set_status(document.id, DocumentStatus.indexed, title=drafts[0].title)
        await self.notifier.publish(
            document.owner_id,
            document_event(
                document_id=document.id,
                filename=document.filename,
                title=drafts[0].title,
                status=DocumentStatus.indexed.value,
                chunk_count=len(chunks),
            ),
        )

    async def _fail(self, document_id: uuid.UUID, exc: Exception, content_hash: str | None) -> None:
        if isinstance(exc, NoTextError | UnsupportedFileError | EmbeddingError):
            reason = str(exc)
        else:
            reason = "Processing failed unexpectedly. Try uploading the file again."
        async with self.session_factory() as session, session.begin():
            repo = DocumentRepository(session)
            current = await repo.lock_content_hash(document_id)
            if current is None or (content_hash is not None and current != content_hash):
                # Deleted or replaced meanwhile (e.g. the usage row's document vanished).
                logger.info("document superseded", extra={"document_id": str(document_id)})
                return
            await repo.set_status(document_id, DocumentStatus.failed, error=reason[:500])
            document = await repo.get(document_id)
        logger.error(
            "document failed",
            exc_info=exc,
            extra={"document_id": str(document_id), "reason": reason},
        )
        if document is not None:
            await self.notifier.publish(
                document.owner_id,
                document_event(
                    document_id=document.id,
                    filename=document.filename,
                    status=DocumentStatus.failed.value,
                    error=reason[:500],
                ),
            )


async def recover_and_reindex(
    embedder: Embedder, session_factory: async_sessionmaker[AsyncSession] | None = None
) -> list[uuid.UUID]:
    """Startup: queue documents left mid-processing by a restart (AC-18) and documents whose
    vectors come from another embedding model (ADR 0014). Returns the queued ids."""
    async with (session_factory or SessionFactory)() as session, session.begin():
        repo = DocumentRepository(session)
        stale = await repo.mark_stale_for_reindex(embedder.model)
        pending = await repo.reset_processing_to_pending()  # includes the stale ones
    if stale:
        logger.info(
            "re-indexing documents for a new embedding model",
            extra={"count": len(stale), "model": embedder.model},
        )
    service = IngestionService(embedder, session_factory)
    for document_id in pending:
        service.schedule(document_id)
    return pending
