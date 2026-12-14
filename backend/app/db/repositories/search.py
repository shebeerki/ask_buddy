"""The two retrieval branches as SQL (ADR 0002, ADR 0003, ADR 0020). Both filter on the scope
(the user's own chunks, or their classes' materials) and `is_current` inside the index scan
(constitution rule 4). Fusion happens in app/retrieval/."""

import uuid
from dataclasses import dataclass, replace

from pgvector.sqlalchemy import Vector
from sqlalchemy import TextClause, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EMBEDDING_DIM
from app.db.models.chunk import HNSW_EF_SEARCH, HNSW_ITERATIVE_SCAN


@dataclass(frozen=True)
class SearchScope:
    """What one user may search: their own uploads and their classes' materials (ADR 0020)."""

    owner_id: uuid.UUID
    class_ids: tuple[uuid.UUID, ...] = ()
    # Only these documents, still within the scope above; None means all (spec 017, ADR 0022).
    document_ids: tuple[uuid.UUID, ...] | None = None

    def narrowed(self, document_ids: tuple[uuid.UUID, ...]) -> "SearchScope":
        return replace(self, document_ids=document_ids)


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
# User input is only ever a bind parameter (:q, :owner_id, :class_ids, :document_ids, :k, :qvec).
# Scope (ADR 0020): the user's own chunks, or their classes' materials. An empty :class_ids
# array matches nothing, so the scope is then just the owner. Same filter in both branches.
_BM25 = """
    SELECT c.id, c.document_id, d.filename, c.title, c.heading_path, c.content, c.page_number,
           pdb.score(c.id) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE (c.content ||| :q OR c.title ||| :q OR c.heading_path ||| :q)
      AND (c.owner_id = :owner_id OR c.class_id = ANY(CAST(:class_ids AS uuid[])))
      AND c.is_current
    ORDER BY score DESC
    LIMIT :k
"""

# Must order by the plain column so chunks_embedding_hnsw_idx is used.
_VECTOR = """
    SELECT c.id, c.document_id, d.filename, c.title, c.heading_path, c.content, c.page_number,
           1 - (c.embedding <=> :qvec) AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE (c.owner_id = :owner_id OR c.class_id = ANY(CAST(:class_ids AS uuid[])))
      AND c.is_current
      AND c.embedding_model = :model  -- vectors of different models aren't comparable
    ORDER BY c.embedding <=> :qvec
    LIMIT :k
"""

# A picked class, subject or chapter (spec 017) adds one filter at the same place in both
# branches: inside the scan, before ranking. Without a pick the queries are exactly as above.
_CURRENT = "AND c.is_current"
_PICKED = "AND c.is_current AND c.document_id = ANY(CAST(:document_ids AS uuid[]))"


def _vector_sql(sql: str) -> TextClause:
    return text(sql).bindparams(bindparam("qvec", type_=Vector(EMBEDDING_DIM)))


_BM25_SQL = text(_BM25)
_BM25_PICKED_SQL = text(_BM25.replace(_CURRENT, _PICKED))
_VECTOR_SQL = _vector_sql(_VECTOR)
_VECTOR_PICKED_SQL = _vector_sql(_VECTOR.replace(_CURRENT, _PICKED))


_BY_IDS_SQL = text("""
    SELECT c.id, c.document_id, d.filename, c.title, c.heading_path, c.content, c.page_number,
           0.0 AS score
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE c.id = ANY(CAST(:ids AS bigint[]))
      AND (c.owner_id = :owner_id OR c.class_id = ANY(CAST(:class_ids AS uuid[])))
""")


class SearchRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def bm25(self, scope: SearchScope, query: str, k: int) -> list[ChunkHit]:
        if not query.strip():
            return []
        sql = _BM25_SQL if scope.document_ids is None else _BM25_PICKED_SQL
        rows = await self.session.execute(sql, {"q": query, **_scope_params(scope), "k": k})
        return [ChunkHit(*row) for row in rows.all()]

    async def vector(
        self, scope: SearchScope, qvec: list[float], k: int, model: str
    ) -> list[ChunkHit]:
        """Nearest chunks embedded by `model` (the query's model): after a model switch,
        documents not yet re-indexed are found by BM25 only, never by meaningless scores."""
        # SET LOCAL lasts until the end of the current transaction only.
        await self.session.execute(text(f"SET LOCAL hnsw.ef_search = {int(HNSW_EF_SEARCH)}"))
        await self.session.execute(text(f"SET LOCAL hnsw.iterative_scan = {HNSW_ITERATIVE_SCAN}"))
        sql = _VECTOR_SQL if scope.document_ids is None else _VECTOR_PICKED_SQL
        rows = await self.session.execute(
            sql, {"qvec": qvec, **_scope_params(scope), "k": k, "model": model}
        )
        return [ChunkHit(*row) for row in rows.all()]

    async def hits_by_ids(self, scope: SearchScope, ids: list[int]) -> list[ChunkHit]:
        """Chunks by id, in the order given, limited to `scope` (used by the eval to rebuild
        the passages an answer was given). Ids outside the scope, or gone, are left out."""
        if not ids:
            return []
        params = {"ids": ids, "owner_id": scope.owner_id, "class_ids": list(scope.class_ids)}
        rows = await self.session.execute(_BY_IDS_SQL, params)
        by_id = {hit.chunk_id: hit for hit in (ChunkHit(*row) for row in rows.all())}
        return [by_id[i] for i in ids if i in by_id]


def _scope_params(scope: SearchScope) -> dict[str, object]:
    params: dict[str, object] = {"owner_id": scope.owner_id, "class_ids": list(scope.class_ids)}
    if scope.document_ids is not None:
        params["document_ids"] = list(scope.document_ids)
    return params
