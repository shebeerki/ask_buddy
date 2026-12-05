"""Cache of embeddings keyed by (model, sha256 of the embedded text).

Lets re-chunking or re-indexing skip provider calls for text already embedded.
"""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import EMBEDDING_DIM, Base, CreatedAtMixin


class EmbeddingCache(CreatedAtMixin, Base):
    __tablename__ = "embedding_cache"

    embedding_model: Mapped[str] = mapped_column(Text, primary_key=True)
    content_hash: Mapped[str] = mapped_column(Text, primary_key=True)  # sha256 of input text
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
