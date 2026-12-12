"""An admin's decision on a held upload (spec 016 AC-23, ADR 0021).

Approve: the file goes back to `pending` with `review_decision='approved'` and is processed
again; ingestion then skips the review. Reject: `rejected` for good, no chunks. Either way the
uploader is told, and who decided, when, and the note are kept on the row.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, DocumentStatus, ReviewDecision, User
from app.db.repositories.documents import DocumentRepository
from app.notifications.service import Notifier, document_event


class ReviewError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class ReviewService:
    def __init__(self, session: AsyncSession, notifier: Notifier):
        self.session = session
        self.notifier = notifier
        self.repo = DocumentRepository(session)

    async def decide(
        self, admin: User, document_id: uuid.UUID, approve: bool, note: str | None
    ) -> tuple[Document, bool]:
        """Returns the document and whether it must now be processed. Commits."""
        document = await self.repo.lock(document_id)
        if document is None:
            raise ReviewError(404, "Resource not found.")
        if document.status != DocumentStatus.pending_verification.value:
            raise ReviewError(409, "Only files waiting for verification can be decided.")
        document.review_decision = (
            ReviewDecision.approved if approve else ReviewDecision.rejected
        ).value
        document.reviewed_by = admin.id
        document.reviewed_at = datetime.now(UTC)
        document.review_note = note.strip() if note and note.strip() else None
        document.status = (DocumentStatus.pending if approve else DocumentStatus.rejected).value
        await self.session.commit()
        await self.session.refresh(document)
        await self.notifier.publish(
            document.owner_id,
            document_event(
                document_id=document.id,
                filename=document.filename,
                status=document.status,
                error=None if approve else (document.review_note or "Not approved by an admin."),
            ),
        )
        return document, approve
