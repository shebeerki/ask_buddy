"""A document's file after upload: receive it, replace it, delete it (spec 005).

What is removed and what is kept on replace and delete:
- removed: the stored file and the document's chunks (its search entries, both indexes);
  on delete also the documents row. Chunks go first, so search never returns old text.
- kept: embedding_cache. It is keyed by (model, sha256 of the text), not by document, so a
  replaced file re-uses the vectors of every passage that didn't change, and re-uploading a
  deleted file costs no embedding calls. llm_usage rows are kept too (document_id becomes NULL
  on delete) because they are the token-usage history.
"""

import asyncio
import contextlib
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.access import can_change_document
from app.config import settings
from app.db.models import Document, DocumentStatus, User
from app.db.repositories.documents import DocumentRepository
from app.db.repositories.search import SearchScope
from app.ingestion.parsers import MIME_TYPES, UnsupportedFileError, check_content
from app.notifications.service import Notifier, document_deleted_event, document_event
from app.utils import MaxFileSIzeError, save_and_hash


class DocumentNotFoundError(Exception):
    pass


class FileRejectedError(Exception):
    """The upload can't be accepted; `status_code` is the HTTP status to answer with."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class DuplicateDocumentError(Exception):
    def __init__(self, existing: Document):
        super().__init__(f"You already uploaded this file as “{existing.filename}”.")
        self.existing = existing


@dataclass(frozen=True)
class ReceivedFile:
    path: Path
    filename: str  # the user's name, display only
    extension: str
    content_hash: str
    size: int

    @property
    def mime_type(self) -> str:
        return MIME_TYPES[self.extension]

    def discard(self) -> None:
        with contextlib.suppress(OSError):
            self.path.unlink(missing_ok=True)


async def receive_file(upload: UploadFile, stored_stem: str) -> ReceivedFile:
    """Save the upload as '<UPLOAD_DIR>/<stored_stem><ext>' and check it. The user's file name
    is never used as a path. Nothing is left on disk if a check fails."""
    filename = Path(upload.filename or "").name
    extension = Path(filename).suffix.lower()
    if extension not in settings.allowed_extensions:
        allowed = ", ".join(sorted(settings.allowed_extensions))
        raise FileRejectedError(415, f"Unsupported file type. Allowed: {allowed}.")

    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = settings.UPLOAD_DIR / f"{stored_stem}{extension}"
    try:
        content_hash, size = await save_and_hash(upload, dest, settings.max_upload_bytes)
        if size == 0:
            raise FileRejectedError(422, "The file is empty.")
        check_content(dest, extension)
    except MaxFileSIzeError:
        dest.unlink(missing_ok=True)
        raise FileRejectedError(
            413, f"The file is larger than {settings.MAX_UPLOAD_MB} MB."
        ) from None
    except UnsupportedFileError as exc:
        dest.unlink(missing_ok=True)
        raise FileRejectedError(415, str(exc)) from None
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return ReceivedFile(dest, filename, extension, content_hash, size)


def _remove(path: str) -> None:
    with contextlib.suppress(OSError):
        Path(path).unlink(missing_ok=True)


class DocumentService:
    def __init__(self, session: AsyncSession, notifier: Notifier):
        self.session = session
        self.repo = DocumentRepository(session)
        self.notifier = notifier

    async def stored_file(self, scope: SearchScope | None, document_id: uuid.UUID) -> Document:
        """The document, if the scope may read it (None: any, for admins reviewing) and its
        file is still on disk."""
        document = (
            await self.repo.get(document_id)
            if scope is None
            else await self.repo.get_readable(scope, document_id)
        )
        if document is None or not await asyncio.to_thread(Path(document.storage_path).is_file):
            raise DocumentNotFoundError
        return document

    async def _lock_changeable(self, user: User, document_id: uuid.UUID) -> Document:
        document = await self.repo.lock(document_id)
        if document is None or not await can_change_document(self.session, user, document):
            raise DocumentNotFoundError
        return document

    async def replace(
        self, user: User, document_id: uuid.UUID, upload: UploadFile
    ) -> tuple[Document, bool]:
        """Swap in a new file. Returns the document and whether it must be (re)processed.

        The row is locked for the whole swap, so a concurrent replace waits, and an ingestion
        run still working on the old file sees the new content_hash and discards its result.
        """
        document = await self._lock_changeable(user, document_id)
        owner_id = document.owner_id
        # A new stored name per version: the old file stays readable until the swap commits.
        received = await receive_file(upload, f"{document.id}-{uuid.uuid4().hex[:8]}")
        committed = False
        try:
            if received.content_hash == document.content_hash:
                # Same bytes: nothing to re-index, unless the last attempt failed (a retry).
                if document.status != DocumentStatus.failed.value:
                    return document, False
                await self.repo.set_status(document.id, DocumentStatus.pending)
                await self.session.commit()
                committed = True
                await self.session.refresh(document)
                return document, True

            other = await self.repo.get_by_hash(owner_id, received.content_hash, document.class_id)
            if other is not None:
                raise DuplicateDocumentError(other)

            old_path = document.storage_path
            await self.repo.delete_chunks(document.id)  # embedding_cache is untouched
            document.filename = received.filename
            document.mime_type = received.mime_type
            document.size_bytes = received.size
            document.storage_path = str(received.path)
            document.content_hash = received.content_hash
            document.title = None
            document.status = DocumentStatus.pending.value
            document.error = None
            # A new file is reviewed again (ADR 0021).
            document.review = None
            document.review_decision = None
            document.reviewed_by = None
            document.reviewed_at = None
            document.review_note = None
            await self.session.commit()
            committed = True
        finally:
            if not committed:
                received.discard()
        _remove(old_path)
        await self.session.refresh(document)
        await self.notifier.publish(
            owner_id,
            document_event(
                document_id=document.id,
                filename=document.filename,
                status=DocumentStatus.pending.value,
            ),
        )
        return document, True

    async def delete(self, user: User, document_id: uuid.UUID) -> None:
        document = await self._lock_changeable(user, document_id)
        owner_id = document.owner_id
        path, filename = document.storage_path, document.filename
        # Chunks cascade with the row; embedding_cache has no link to documents and stays.
        await self.repo.delete(document.id)
        await self.session.commit()
        _remove(path)
        await self.notifier.publish(
            owner_id, document_deleted_event(document_id=document_id, filename=filename)
        )
