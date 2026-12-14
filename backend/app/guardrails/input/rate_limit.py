"""Per-user question rate limits, counted in Redis (spec 010, AC-5).

Fixed windows (this minute, this UTC day): two INCRs per question. If Redis is unreachable the
limit is skipped (fail open): a Redis outage must not take chat down with it.
"""

import logging
import time
import uuid

import redis.asyncio as redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class RateLimitedError(Exception):
    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


class QuestionRateLimiter:
    def __init__(self, client: "redis.Redis | None", per_minute: int, per_day: int):
        self.client = client
        self.per_minute = per_minute
        self.per_day = per_day

    async def check(self, user_id: uuid.UUID, now: float | None = None) -> None:
        """Count one question; raise `RateLimitedError` if it is over a limit."""
        if self.client is None:
            return
        now = time.time() if now is None else now
        minute, day = int(now // 60), int(now // 86_400)
        minute_key = f"ratelimit:chat:{user_id}:m:{minute}"
        day_key = f"ratelimit:chat:{user_id}:d:{day}"
        try:
            async with self.client.pipeline(transaction=True) as pipe:
                pipe.incr(minute_key)
                pipe.expire(minute_key, 120)
                pipe.incr(day_key)
                pipe.expire(day_key, 2 * 86_400)
                in_minute, _, in_day, _ = await pipe.execute()
        except RedisError:
            logger.exception("rate limit check failed; allowing the question")
            return
        if int(in_minute) > self.per_minute:
            raise RateLimitedError(
                f"You're asking very quickly (limit {self.per_minute} questions a minute). "
                "Wait a moment and try again.",
                retry_after=max(1, 60 - int(now % 60)),
            )
        if int(in_day) > self.per_day:
            raise RateLimitedError(
                f"You've reached today's limit of {self.per_day} questions. It resets at "
                "midnight UTC.",
                retry_after=max(1, 86_400 - int(now % 86_400)),
            )
