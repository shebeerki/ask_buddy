"""Bulk upload of class materials as one tracked batch (spec 016 AC-13, AC-14).

Each file goes through the same checks as a single upload (type, size, content, duplicate within
the class) and, if accepted, the same processing: review, then indexing. One bad file doesn't
stop the others; the result lists every file.
"""

import uuid

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, UploadBatch, User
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
    ):
        self.filename = filename
        self.document = document
        self.error = error
        self.existing_id = existing_id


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
                existing = await self.documents.get_by_hash(
                    user.id, received.content_hash, class_id
                )
                if existing is not None:
                    received.discard()
                    results.append(
                        BatchFile(
                            filename,
                            error=f"Already in this class as “{existing.filename}”.",
                            existing_id=existing.id,
                        )
                    )
                    continue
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
                results.append(BatchFile(received.filename, document=document))
            await self.session.commit()
        except BaseException:
            for received in received_paths:
                received.discard()
            raise
        return batch, results
