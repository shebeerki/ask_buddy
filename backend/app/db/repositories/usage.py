"""Token usage rows (spec 003). Writing one never fails the request that caused it."""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import LlmUsage, UsageKind

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UsageTotals:
    kind: str
    model: str
    calls: int
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int


class UsageRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def record(self, usage: LlmUsage) -> None:
        self.session.add(usage)
        await self.session.flush()
        logger.info(
            "llm usage",
            extra={
                "kind": usage.kind,
                "provider": usage.provider,
                "model": usage.model,
                "user_id": str(usage.user_id) if usage.user_id else None,
                "session_id": str(usage.session_id) if usage.session_id else None,
                "document_id": str(usage.document_id) if usage.document_id else None,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cache_read_input_tokens": usage.cache_read_input_tokens,
                "cache_creation_input_tokens": usage.cache_creation_input_tokens,
                "ttft_ms": usage.time_to_first_token_ms,
                "duration_ms": usage.duration_ms,
            },
        )

    async def totals(self, user_id: uuid.UUID) -> list[UsageTotals]:
        rows = await self.session.execute(
            select(
                LlmUsage.kind,
                LlmUsage.model,
                func.count(),
                func.coalesce(func.sum(LlmUsage.input_tokens), 0),
                func.coalesce(func.sum(LlmUsage.output_tokens), 0),
                func.coalesce(func.sum(LlmUsage.cache_read_input_tokens), 0),
                func.coalesce(func.sum(LlmUsage.cache_creation_input_tokens), 0),
            )
            .where(LlmUsage.user_id == user_id)
            .group_by(LlmUsage.kind, LlmUsage.model)
            .order_by(LlmUsage.kind, LlmUsage.model)
        )
        return [
            UsageTotals(
                kind=str(kind),
                model=str(model),
                calls=int(calls),
                input_tokens=int(inp),
                output_tokens=int(out),
                cache_read_input_tokens=int(read),
                cache_creation_input_tokens=int(write),
            )
            for kind, model, calls, inp, out, read, write in rows.all()
        ]


__all__ = ["UsageKind", "UsageRepository", "UsageTotals"]
