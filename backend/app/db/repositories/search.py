"""The two retrieval branches as SQL (ADR 0002, ADR 0003, ADR 0020). Both filter on the scope
(the user's own chunks, or their classes' materials) and `is_current` inside the index scan
(constitution rule 4). Fusion happens in app/retrieval/."""

import uuid
from dataclasses import dataclass

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EMBEDDING_DIM
from app.db.models.chunk import HNSW_EF_SEARCH, HNSW_ITERATIVE_SCAN


@dataclass(frozen=True)
class SearchScope:
    """What one user may search: their own uploads and their classes' materials (ADR 0020)."""

    owner_id: uuid.UUID
    class_ids: tuple[uuid.UUID, ...] = ()


@dataclass(frozen=True)
class ChunkHit:
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    title: str
    heading_path: str
    content: str
    page_number: int | None
    score: float  # BM25 score, or cosine similarity for the vector branch


# `|||` is pg_search's match-any-term operator. The query runs against title, heading and
# content; pdb.score() is the BM25 score of the whole row.
# User input is only ever a bind parameter (:q, :owner_id, :class_ids, :k, :qvec).
# Scope (ADR 0020): the user's own chunks, or their classes' materials. An empty :class_ids
# array matches nothing, so the scope is then just the owner. Same filter in both branches.
_BM25_SQL = text("""
    SELECT c.id, c.document_id, d.filename, c.title, c.heading_path, c.content, c.page_number,
           pdb.score(c.id) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE (c.content ||| :q OR c.title ||| :q OR c.heading_path ||| :q)
      AND (c.owner_id = :owner_id OR c.class_id = ANY(CAST(:class_ids AS uuid[])))
      AND c.is_current
    ORDER BY score DESC
    LIMIT :k
""")

# Must order by the plain column so chunks_embedding_hnsw_idx is used.
_VECTOR_SQL = text("""
    SELECT c.id, c.document_id, d.filename, c.title, c.heading_path, c.content, c.page_number,
           1 - (c.embedding <=> :qvec) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE (c.owner_id = :owner_id OR c.class_id = ANY(CAST(:class_ids AS uuid[])))
      AND c.is_current
      AND c.embedding_model = :model  -- vectors of different models aren't comparable
    ORDER BY c.embedding <=> :qvec
    LIMIT :k
""").bindparams(bindparam("qvec", type_=Vector(EMBEDDING_DIM)))


class SearchRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def bm25(self, scope: SearchScope, query: str, k: int) -> list[ChunkHit]:
        if not query.strip():
            return []
        rows = await self.session.execute(_BM25_SQL, {"q": query, **_scope_params(scope), "k": k})
        return [ChunkHit(*row) for row in rows.all()]

    async def vector(
        self, scope: SearchScope, qvec: list[float], k: int, model: str
    ) -> list[ChunkHit]:
        """Nearest chunks embedded by `model` (the query's model): after a model switch,
        documents not yet re-indexed are found by BM25 only, never by meaningless scores."""
        # SET LOCAL lasts until the end of the current transaction only.
        await self.session.execute(text(f"SET LOCAL hnsw.ef_search = {int(HNSW_EF_SEARCH)}"))
        await self.session.execute(text(f"SET LOCAL hnsw.iterative_scan = {HNSW_ITERATIVE_SCAN}"))
        rows = await self.session.execute(
            _VECTOR_SQL, {"qvec": qvec, **_scope_params(scope), "k": k, "model": model}
        )
        return [ChunkHit(*row) for row in rows.all()]


def _scope_params(scope: SearchScope) -> dict[str, object]:
    return {"owner_id": scope.owner_id, "class_ids": list(scope.class_ids)}
