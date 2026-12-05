"""Live notifications over a WebSocket, with replay of what the user missed (ADR 0006).

Protocol (JSON text frames):
- client → server, first message within 10 s: {"type": "auth", "token": "<JWT>", "last_id": "<id>|null"}
- server → client: {"type": "ready", "last_id": "..."}, then
  {"type": "notification", "id": "...", "event": {...}} for each event (missed ones first),
  and {"type": "ping"} when idle. The client stores the last `id` it handled and sends it as
  `last_id` when it reconnects.
- Close codes: 4401 not signed in, 4403 origin not allowed, 1013 notifications unavailable.

The token travels in the first message, not the URL, so it never appears in access logs.
"""

import asyncio
import contextlib
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError

from app.config import settings
from app.db.models import User
from app.db.session import SessionFactory
from app.notifications.service import RedisNotifier, get_redis_notifier, valid_stream_id
from app.security import InvalidTokenError, decode_access_token

logger = logging.getLogger(__name__)
router = APIRouter(tags=["notifications"])

AUTH_TIMEOUT_S = 10
IDLE_PING_MS = 20_000  # also how long one Redis read waits for new events

CLOSE_UNAUTHORIZED = 4401
CLOSE_FORBIDDEN_ORIGIN = 4403
CLOSE_TRY_AGAIN_LATER = 1013


@router.websocket("/notifications/ws")
async def notifications_ws(websocket: WebSocket) -> None:
    # Browsers don't apply CORS to WebSockets, so check the Origin here.
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        await websocket.close(code=CLOSE_FORBIDDEN_ORIGIN)
        return
    await websocket.accept()

    user_id, last_id = await _authenticate(websocket)
    if user_id is None:
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return
    notifier = get_redis_notifier()
    if notifier is None:
        await websocket.close(code=CLOSE_TRY_AGAIN_LATER)
        return

    try:
        if last_id is None:  # first connection from this browser: only new events from now on
            last_id = await notifier.latest_id(user_id)
        await websocket.send_json({"type": "ready", "last_id": last_id})
        pump = asyncio.create_task(_pump(websocket, notifier, user_id, last_id))
        watch = asyncio.create_task(_watch_client(websocket))
        done, pending = await asyncio.wait({pump, watch}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        for task in done:
            if not task.cancelled() and (exc := task.exception()) is not None:
                raise exc
    except (WebSocketDisconnect, RuntimeError):
        pass  # the client went away; RuntimeError: send after close
    except RedisError:
        logger.exception("notification stream failed", extra={"user_id": str(user_id)})
        with contextlib.suppress(Exception):
            await websocket.close(code=CLOSE_TRY_AGAIN_LATER)


async def _authenticate(websocket: WebSocket) -> tuple[uuid.UUID | None, str | None]:
    try:
        message = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_S)
    except (TimeoutError, WebSocketDisconnect, ValueError, KeyError):
        return None, None
    if not isinstance(message, dict) or message.get("type") != "auth":
        return None, None
    try:
        user_id = decode_access_token(str(message.get("token", "")))
    except InvalidTokenError:
        return None, None
    async with SessionFactory() as session:
        user = await session.get(User, user_id)
    if user is None or not user.is_active:
        return None, None
    return user_id, valid_stream_id(message.get("last_id"))


async def _pump(
    websocket: WebSocket, notifier: RedisNotifier, user_id: uuid.UUID, last_id: str
) -> None:
    while True:
        events = await notifier.read(user_id, last_id, block_ms=IDLE_PING_MS)
        if not events:
            await websocket.send_json({"type": "ping"})
            continue
        for event_id, event in events:
            await websocket.send_json({"type": "notification", "id": event_id, "event": event})
            last_id = event_id


async def _watch_client(websocket: WebSocket) -> None:
    """Returns when the client disconnects. Client messages after auth are ignored."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
