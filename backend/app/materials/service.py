"""Bulk upload of class materials as one tracked batch (spec 016 AC-13, AC-14).

Each file goes through the same checks as a single upload (type, size, content) and, if accepted,
the same processing: review, then indexing. One bad file doesn't stop the others; the result lists
every file.

Content the class already has (spec 019, ADR 0025): a failed copy is retried in this upload; a
copy held for review or rejected refuses the file; the same name is a duplicate; under another name
the file is accepted, and processing copies the ready copy's chunks instead of redoing the work.
"""

import uuid

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, DocumentStatus, UploadBatch, User
from app.db.repositories.documents import DocumentRepository
from app.db.repositories.schools import SchoolRepository
from app.documents.service import FileRejectedError, receive_file


class BatchFile:
    def __init__(
        self,
        filename: str,
        document: Document | None = None,
        error: str | None = None,
        existing_id: uuid.UUID | None = None,
        note: str | None = None,
    ):
        self.filename = filename
        self.document = document
        self.error = error
        self.existing_id = existing_id
        self.note = note


class MaterialsService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.documents = DocumentRepository(session)
        self.schools = SchoolRepository(session)

    async def upload_batch(
        self,
        user: User,
        class_id: uuid.UUID,
        name: str,
        files: list[UploadFile],
        subject: str | None = None,
    ) -> tuple[UploadBatch, list[BatchFile]]:
        """Save every acceptable file as a pending class document. Commits once at the end;
        the caller queues processing for each accepted document."""
        batch = await self.schools.create_batch(
            class_id, user.id, name, await self.schools.subject_for(class_id, subject)
        )
        results: list[BatchFile] = []
        received_paths = []
        seen: dict[str, str] = {}  # content hash -> file name, for duplicates inside the batch
        retried: list[Document] = []
        try:
            for position, upload in enumerate(files):
                filename = upload.filename or "file"
                document_id = uuid.uuid4()
                try:
                    received = await receive_file(upload, str(document_id))
                except FileRejectedError as exc:
                    results.append(BatchFile(filename, error=str(exc)))
                    continue
                if received.content_hash in seen:
                    received.discard()
                    results.append(
                        BatchFile(filename, error=f"Same file as “{seen[received.content_hash]}”.")
                    )
                    continue
                matches = await self.documents.same_content(
                    received.content_hash, class_id, user.id
                )
                failed = next((d for d in matches if d.status == DocumentStatus.failed.value), None)
                if failed is not None:
                    # Same bytes as a file that failed: retry it here instead of adding another.
                    received.discard()
                    seen[received.content_hash] = received.filename
                    previous = failed.filename
                    failed.filename = received.filename
                    failed.batch_id = batch.id
                    failed.batch_position = position
                    failed.status = DocumentStatus.pending.value
                    failed.error = None
                    retried.append(failed)
                    results.append(
                        BatchFile(
                            received.filename,
                            document=failed,
                            note=f"Retrying the upload of “{previous}” that failed.",
                        )
                    )
                    continue
                refusal = _refusal(matches, received.filename)
                if refusal is not None:
                    received.discard()
                    reason, existing = refusal
                    results.append(BatchFile(filename, error=reason, existing_id=existing.id))
                    continue
                ready = next((d for d in matches if d.status == DocumentStatus.indexed.value), None)
                note = (
                    f"Same content as “{ready.filename}”: ready without processing it again."
                    if ready is not None
                    else None
                )
                seen[received.content_hash] = received.filename
                received_paths.append(received)
                document = await self.documents.create(
                    Document(
                        id=document_id,
                        owner_id=user.id,
                        filename=received.filename,
                        mime_type=received.mime_type,
                        size_bytes=received.size,
                        storage_path=str(received.path),
                        content_hash=received.content_hash,
                        class_id=class_id,
                        batch_id=batch.id,
                        batch_position=position,
                        doc_type="class_material",
                        trust_level=f"{user.role}_upload",
                    )
                )
                results.append(BatchFile(received.filename, document=document, note=note))
            await self.session.commit()
            for document in retried:  # changed rows expire on commit; load them for the reply
                await self.session.refresh(document)
        except BaseException:
            for received in received_paths:
                received.discard()
            raise
        return batch, results


def _refusal(matches: list[Document], filename: str) -> tuple[str, Document] | None:
    """Why a file whose content the class already has is refused, if it is (spec 019 AC-4,
    AC-5). A held or rejected copy refuses it whatever the name: a new name never skips the
    content check."""
    for document in matches:
        if document.status == DocumentStatus.pending_verification.value:
            return f"Same content as “{document.filename}”, which is waiting for review.", document
        if document.status == DocumentStatus.rejected.value:
            return f"Same content as “{document.filename}”, which was rejected.", document
    for document in matches:
        if document.filename.casefold() == filename.casefold():
            return f"Already in this class as “{document.filename}”.", document
    return None
