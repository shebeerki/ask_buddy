"""Vectors already paid for, keyed by (model, sha256 of the embedding input) (ADR 0001)."""

from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EmbeddingCache


class EmbeddingCacheRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_many(self, model: str, hashes: list[str]) -> dict[str, list[float]]:
        """Return the cached vectors for these hashes and bump `last_used_at` on the hits."""
        if not hashes:
            return {}
        result = await self.session.execute(
            select(EmbeddingCache.content_hash, EmbeddingCache.embedding).where(
                EmbeddingCache.embedding_model == model,
                EmbeddingCache.content_hash.in_(set(hashes)),
            )
        )
        found = {h: list(v) for h, v in result.all()}
        if found:
            await self.session.execute(
                update(EmbeddingCache)
                .where(
                    EmbeddingCache.embedding_model == model,
                    EmbeddingCache.content_hash.in_(found.keys()),
                )
                .values(last_used_at=func.now())
            )
        return found

    async def put_many(self, model: str, items: dict[str, list[float]]) -> None:
        if not items:
            return
        await self.session.execute(
            insert(EmbeddingCache)
            .values(
                [
                    {"embedding_model": model, "content_hash": h, "embedding": v}
                    for h, v in items.items()
                ]
            )
            .on_conflict_do_nothing()
        )

    async def prune(self, older_than: datetime) -> int:
        result = await self.session.execute(
            delete(EmbeddingCache).where(EmbeddingCache.last_used_at < older_than)
        )
        return int(result.rowcount)  # type: ignore[attr-defined]  # CursorResult
