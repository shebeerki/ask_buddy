"""Per-user notifications kept in a Redis Stream (ADR 0006).

One stream per user, `notifications:{user_id}`. Publishing appends an event; a connected
WebSocket reads the stream from the last id its client saw, so the same read both replays
what the user missed while offline and then waits for new events. Nothing can fall in the gap
between "missed" and "live", because there is only one source.

Redis is a delivery cache, not the source of truth: document status lives in Postgres, and the
UI reloads it whenever the socket (re)connects.
"""

import asyncio
import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

import redis.asyncio as redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger(__name__)

_STREAM_ID = re.compile(r"^\d{1,20}-\d{1,20}$")

Event = dict[str, Any]


class Notifier(Protocol):
    async def publish(self, user_id: uuid.UUID, event: Event) -> str | None:
        """Store and deliver an event; return its id, or None if it couldn't be stored."""
        ...


def stream_key(user_id: uuid.UUID) -> str:
    return f"notifications:{user_id}"


def valid_stream_id(value: object) -> str | None:
    return value if isinstance(value, str) and _STREAM_ID.match(value) else None


class RedisNotifier:
    def __init__(self, client: "redis.Redis", retention_seconds: int, max_per_user: int):
        self.client = client
        self.retention_seconds = retention_seconds
        self.max_per_user = max_per_user

    async def publish(self, user_id: uuid.UUID, event: Event) -> str | None:
        payload = {**event, "at": datetime.now(UTC).isoformat(timespec="seconds")}
        key = stream_key(user_id)
        try:
            async with self.client.pipeline(transaction=True) as pipe:
                pipe.xadd(key, {"data": json.dumps(payload)}, maxlen=self.max_per_user)
                pipe.expire(key, self.retention_seconds)
                event_id, _ = await pipe.execute()
            return str(event_id)
        except RedisError:
            # Notifications are best effort: a Redis outage must never fail an upload.
            logger.exception("notification not stored", extra={"user_id": str(user_id)})
            return None

    async def latest_id(self, user_id: uuid.UUID) -> str:
        """The newest event id, or "0-0" when the user has none (then every new event
        counts as new)."""
        newest = await self.client.xrevrange(stream_key(user_id), count=1)
        return str(newest[0][0]) if newest else "0-0"

    async def read(
        self, user_id: uuid.UUID, after_id: str, block_ms: int, count: int = 100
    ) -> list[tuple[str, Event]]:
        """Events after `after_id`, oldest first. Waits up to `block_ms` when there are none."""
        response: Any = await self.client.xread(
            {stream_key(user_id): after_id}, count=count, block=block_ms
        )
        # [[stream, [(id, {field: value}), ...]]] (RESP2, the client's default protocol).
        streams = [entries for _stream, entries in response or []]
        events: list[tuple[str, Event]] = []
        for entries in streams:
            for event_id, fields in entries:
                try:
                    events.append((str(event_id), json.loads(fields["data"])))
                except (KeyError, ValueError):
                    logger.warning("skipping malformed notification", extra={"id": event_id})
        return events


class NullNotifier:
    """Used when Redis isn't configured (e.g. API tests without the app lifespan)."""

    async def publish(self, user_id: uuid.UUID, event: Event) -> str | None:
        return None


class _State:
    client: "redis.Redis | None" = None


state = _State()


CONNECT_ATTEMPTS = 5
READ_TIMEOUT_S = 30  # > the longest XREAD BLOCK (routes/notifications.py IDLE_PING_MS)


def redis_target(url: str) -> str:
    """Where a Redis URL points, without its password: safe to log."""
    parts = urlsplit(url)
    auth = "with password" if parts.password else "no password"
    return f"{parts.hostname}:{parts.port or 6379}{parts.path or '/0'} ({auth})"


async def connect(attempts: int = CONNECT_ATTEMPTS) -> None:
    """Called from the app lifespan: the client belongs to the running event loop.

    Never fails the startup. A private network can take a moment after a container boots,
    so the first check is retried (about 10 s in all). If Redis is still unreachable the
    client is kept anyway: it reconnects on the next call, so notifications start working
    as soon as Redis is back.
    """
    target = redis_target(settings.REDIS_URL)
    state.client = redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        protocol=2,  # read() parses RESP2 replies; don't depend on the library default
        socket_connect_timeout=5,  # fail fast on a wrong host
        # redis-py 8 defaults reads to a 5 s timeout, which kills the WebSocket's blocking
        # XREAD (it waits up to 20 s for new events). Must stay above that wait.
        socket_timeout=READ_TIMEOUT_S,
        health_check_interval=30,  # re-check idle pooled connections before reuse
    )
    for attempt in range(1, attempts + 1):
        try:
            await state.client.ping()
        except RedisError as exc:
            if attempt == attempts:
                logger.error(
                    "redis unreachable; notifications resume when it is back",
                    extra={"redis": target, "error": f"{type(exc).__name__}: {exc}"},
                )
                return
            await asyncio.sleep(attempt)  # 1, 2, 3, 4 s
        else:
            logger.info("redis connected", extra={"redis": target, "attempts": attempt})
            return


async def close() -> None:
    if state.client is not None:
        await state.client.aclose()
        state.client = None


def redis_client() -> "redis.Redis | None":
    """The app's shared Redis client (also used for rate limits), or None before startup."""
    return state.client


def get_redis_notifier() -> RedisNotifier | None:
    if state.client is None:
        return None
    return RedisNotifier(
        state.client,
        retention_seconds=settings.NOTIFICATION_RETENTION_DAYS * 24 * 3600,
        max_per_user=settings.NOTIFICATION_MAX_PER_USER,
    )


def get_notifier() -> Notifier:
    return get_redis_notifier() or NullNotifier()


def document_event(
    *,
    document_id: uuid.UUID,
    filename: str,
    status: str,
    chunk_count: int = 0,
    title: str | None = None,
    error: str | None = None,
) -> Event:
    return {
        "kind": "document.status",
        "document_id": str(document_id),
        "filename": filename,
        "title": title,
        "status": status,
        "chunk_count": chunk_count,
        "error": error,
    }


def document_deleted_event(*, document_id: uuid.UUID, filename: str) -> Event:
    return {"kind": "document.deleted", "document_id": str(document_id), "filename": filename}


# --- Spec 016: approvals and content review


def account_pending_event(
    *, user_id: uuid.UUID, email: str, full_name: str | None, role: str, class_label: str | None
) -> Event:
    """To the people who can approve a new account (AC-5)."""
    return {
        "kind": "account.pending",
        "user_id": str(user_id),
        "email": email,
        "full_name": full_name,
        "role": role,
        "class": class_label,
    }


def review_flagged_event(
    *,
    document_id: uuid.UUID,
    filename: str,
    uploader_email: str,
    school: str | None,
    class_label: str | None,
    categories: list[str],
    reason: str,
) -> Event:
    """To every admin when an upload is held for review (AC-21)."""
    return {
        "kind": "review.flagged",
        "document_id": str(document_id),
        "filename": filename,
        "uploader": uploader_email,
        "school": school,
        "class": class_label,
        "categories": categories,
        "reason": reason,
    }


async def publish_many(notifier: Notifier, user_ids: list[uuid.UUID], event: Event) -> None:
    for user_id in user_ids:
        await notifier.publish(user_id, event)
