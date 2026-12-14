"""Hybrid retrieval: BM25 and vector search over the user's chunks, fused with Reciprocal
Rank Fusion (architecture.md, "Hybrid query")."""

import asyncio
import time
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.db.repositories.search import ChunkHit, SearchRepository, SearchScope
from app.llm.embeddings import Embedder, EmbeddingResult


@dataclass(frozen=True)
class RankedChunk:
    hit: ChunkHit
    rrf_score: float
    bm25_rank: int | None  # 1-based rank in each branch, None if absent
    vector_rank: int | None


@dataclass(frozen=True)
class Branches:
    """Both branches' results before fusion, each in its own rank order (used by the eval)."""

    bm25: list[ChunkHit]
    vector: list[ChunkHit]
    query_embedding: EmbeddingResult
    embed_ms: int


@dataclass(frozen=True)
class RetrievalResult:
    chunks: list[RankedChunk]
    query_embedding: EmbeddingResult
    embed_ms: int


def unique_passages(hits: list[ChunkHit]) -> list[ChunkHit]:
    """Keep the first hit per chunk text, in rank order. Files with the same content have the
    same chunks (spec 019, ADR 0025); one copy is enough for the answer."""
    seen: set[str] = set()
    unique = []
    for hit in hits:
        if hit.content not in seen:
            seen.add(hit.content)
            unique.append(hit)
    return unique


def rrf_fuse(
    bm25: list[ChunkHit], vector: list[ChunkHit], *, k: int, top_n: int
) -> list[RankedChunk]:
    """score(chunk) = sum over branches of 1 / (k + rank). Ties keep BM25's order first."""
    scores: dict[int, float] = {}
    hits: dict[int, ChunkHit] = {}
    ranks: dict[int, dict[str, int]] = {}
    for branch, results in (("bm25", bm25), ("vector", vector)):
        for rank, hit in enumerate(results, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (k + rank)
            hits.setdefault(hit.chunk_id, hit)
            ranks.setdefault(hit.chunk_id, {})[branch] = rank
    order = sorted(scores, key=lambda cid: -scores[cid])  # sorted() is stable
    return [
        RankedChunk(
            hit=hits[cid],
            rrf_score=scores[cid],
            bm25_rank=ranks[cid].get("bm25"),
            vector_rank=ranks[cid].get("vector"),
        )
        for cid in order[:top_n]
    ]


class HybridRetriever:
    def __init__(self, embedder: Embedder, session_factory: async_sessionmaker[AsyncSession]):
        self.embedder = embedder
        self.session_factory = session_factory

    async def branches(self, scope: SearchScope, query: str) -> Branches:
        """The top `RETRIEVAL_CANDIDATES` of each branch, both filtered by `scope` in SQL, with
        repeated passages dropped."""
        k = settings.RETRIEVAL_CANDIDATES
        started = time.perf_counter()
        # Embed the question while the BM25 query runs: the embedding call is the slow part.
        embed_task = asyncio.create_task(self.embedder.embed([query], "query"))
        try:
            async with self.session_factory() as session, session.begin():
                bm25 = await SearchRepository(session).bm25(scope, query, k)
        except BaseException:
            embed_task.cancel()
            raise
        embedding = await embed_task
        embed_ms = int((time.perf_counter() - started) * 1000)
        async with self.session_factory() as session, session.begin():
            vector = await SearchRepository(session).vector(
                scope, embedding.vectors[0], k, self.embedder.model
            )
        return Branches(unique_passages(bm25), unique_passages(vector), embedding, embed_ms)

    async def retrieve(self, scope: SearchScope, query: str) -> RetrievalResult:
        found = await self.branches(scope, query)
        fused = rrf_fuse(found.bm25, found.vector, k=settings.RRF_K, top_n=settings.RETRIEVAL_TOP_N)
        return RetrievalResult(fused, found.query_embedding, found.embed_ms)
