"""Searchable chunks with embeddings (specs 002 and 003).

Both search indexes are declared here, so `Base.metadata` is the single source of truth and
`metadata.create_all()` (tests) builds the same schema as the migrations (ADR 0002):

- `chunks_search_idx`: pg_search BM25 over the text fields, plus the filter columns, so
  `owner_id` / `is_current` / `access_level` filters run inside the BM25 scan
  (constitution rule 4).
- `chunks_embedding_hnsw_idx`: pgvector HNSW on the full-precision `vector` column, with
  high-recall graph settings.
- `ix_chunks_owner_id`: B-tree, so for a user with few chunks the planner can pick an exact
  scan of that user's rows instead of the HNSW graph (ADR 0003).

Autogenerate cannot compare the BM25 expression index reliably, so `migrations/env.py`
skips it and the migration creates it with `op.execute(CHUNKS_BM25_INDEX_DDL)`.
Requires pg_search >= 0.20 (installed: 0.27.1) and pgvector >= 0.8 (installed: 0.8.6).
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import EMBEDDING_DIM, Base, CreatedAtMixin

if TYPE_CHECKING:
    from app.db.models.document import Document

BM25_INDEX_NAME = "chunks_search_idx"
HNSW_INDEX_NAME = "chunks_embedding_hnsw_idx"

# HNSW build settings (ADR 0002). Higher than pgvector's defaults (16 / 64) for recall.
HNSW_M = 32
HNSW_EF_CONSTRUCTION = 200
# Query-time settings for the vector branch; apply with SET LOCAL before the query.
HNSW_EF_SEARCH = 200  # must be >= the vector branch's LIMIT
HNSW_ITERATIVE_SCAN = "strict_order"

_ENGLISH = "pdb.unicode_words('stemmer=english')"

# The BM25 index as written in the migration. The first column (`id`) is the key; the
# `key_field` option is a no-op since pg_search 0.26 and is left out.
CHUNKS_BM25_INDEX_DDL = f"""
CREATE INDEX {BM25_INDEX_NAME} ON chunks USING bm25 (
    id,
    (title::{_ENGLISH}),
    (heading_path::{_ENGLISH}),
    (content::{_ENGLISH}),
    (doc_type::pdb.literal),
    (access_level::pdb.literal),
    is_current,
    document_id,
    owner_id,
    class_id
)
"""


class Chunk(CreatedAtMixin, Base):
    __tablename__ = "chunks"
    __table_args__ = (
        # Also serves lookups by document_id and the ON DELETE CASCADE from documents.
        UniqueConstraint("document_id", "chunk_index"),
        # Keyword search. Text fields are stemmed; doc_type and access_level are exact
        # (literal) so they can be filtered; is_current and document_id are fast fields.
        Index(
            BM25_INDEX_NAME,
            "id",
            text(f"(title::{_ENGLISH})"),
            text(f"(heading_path::{_ENGLISH})"),
            text(f"(content::{_ENGLISH})"),
            text("(doc_type::pdb.literal)"),
            text("(access_level::pdb.literal)"),
            "is_current",
            "document_id",
            "owner_id",
            "class_id",
            postgresql_using="bm25",
        ),
        # Vector search: full precision, cosine distance. Query with
        # `ORDER BY embedding <=> :qvec` (Chunk.embedding.cosine_distance(qvec)).
        Index(
            HNSW_INDEX_NAME,
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": HNSW_M, "ef_construction": HNSW_EF_CONSTRUCTION},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_chunks_owner_id", "owner_id"),
        Index("ix_chunks_class_id", "class_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    # Copied from documents.owner_id; every search filters on it (ADR 0003).
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Copied from documents.class_id: class materials are searched by the class (ADR 0020).
    class_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    chunk_index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    heading_path: Mapped[str] = mapped_column(Text, server_default="")
    content: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer)  # PDFs only, for citations
    # Filter columns, copied from the document so both search branches filter in-index.
    doc_type: Mapped[str] = mapped_column(Text)
    access_level: Mapped[str] = mapped_column(Text)
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str] = mapped_column(Text)
    # sha256 of the embedding input; key into embedding_cache (ADR 0001).
    content_hash: Mapped[str] = mapped_column(Text)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, server_default=text("'{}'::jsonb")
    )

    document: Mapped[Document] = relationship(back_populates="chunks")
