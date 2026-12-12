"""Notifications: the Redis stream (store, replay, retention) and the WebSocket end to end.
Needs Redis at REDIS_URL and Postgres at migration head."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import redis.asyncio as redis
from sqlalchemy import delete
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.db.models import User
from app.db.session import SessionFactory
from app.main import app
from app.notifications import service
from app.notifications.service import RedisNotifier, document_event, stream_key
from tests.integration import support

ORIGIN = {"origin": "http://localhost:5173"}


async def test_stream_stores_replays_and_expires() -> None:
    client = redis.from_url(settings.REDIS_URL, decode_responses=True)
    notifier = RedisNotifier(client, retention_seconds=60, max_per_user=3)
    user = uuid.uuid4()
    try:
        assert await notifier.latest_id(user) == "0-0"
        ids = []
        for i in range(5):
            event = document_event(document_id=uuid.uuid4(), filename=f"f{i}.md", status="indexed")
            ids.append(await notifier.publish(user, event))
        assert all(ids)

        # Only the newest `max_per_user` are kept (approximate trimming may keep a few more).
        kept = await notifier.read(user, "0-0", block_ms=10)
        assert 3 <= len(kept) <= 5
        assert kept[-1][1]["filename"] == "f4.md"

        # Replay: everything after an id, oldest first; nothing after the newest.
        after = await notifier.read(user, str(ids[2]), block_ms=10)
        assert [e["filename"] for _, e in after] == ["f3.md", "f4.md"]
        assert await notifier.read(user, str(ids[-1]), block_ms=10) == []
        assert await notifier.latest_id(user) == ids[-1]

        ttl = await client.ttl(stream_key(user))
        assert 0 < ttl <= 60
    finally:
        await client.delete(stream_key(user))
        await client.aclose()


@pytest.fixture
def api() -> Iterator[TestClient]:
    with TestClient(app) as client:  # runs the lifespan: connects Redis in this loop
        yield client


@pytest.fixture
def emails(api: TestClient) -> Iterator[list[str]]:
    created: list[str] = []
    yield created

    async def cleanup() -> None:
        async with SessionFactory() as session, session.begin():
            await session.execute(delete(User).where(User.email.in_(created)))

    assert api.portal is not None
    api.portal.call(cleanup)


def signup(api: TestClient, emails: list[str]) -> str:
    email = f"ws-{uuid.uuid4().hex[:10]}@example.com"
    emails.append(email)
    response = api.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "s3cret-pass", **support.profile(role="teacher")},
    )
    assert response.status_code == 201, response.text
    assert api.portal is not None
    api.portal.call(support.set_status, email)
    return str(response.json()["access_token"])


def upload(api: TestClient, token: str, name: str, body: bytes) -> str:
    response = api.post(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (name, body)},
    )
    assert response.status_code == 202, response.text
    return str(response.json()["id"])


def next_notifications(ws: Any, n: int) -> list[dict[str, Any]]:
    """The next n notifications, skipping pings."""
    out: list[dict[str, Any]] = []
    while len(out) < n:
        message = ws.receive_json()
        if message["type"] == "notification":
            out.append(message)
    return out


def test_live_then_missed_events_are_replayed(api: TestClient, emails: list[str]) -> None:
    token = signup(api, emails)
    other = signup(api, emails)

    with api.websocket_connect("/api/v1/notifications/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "auth", "token": token, "last_id": None})
        assert ws.receive_json()["type"] == "ready"

        doc = upload(api, token, "first.md", b"# First\n\nHello world, this is the first file.")
        processing, indexed = next_notifications(ws, 2)
        assert processing["event"]["status"] == "processing"
        assert indexed["event"] == {
            **indexed["event"],
            "kind": "document.status",
            "document_id": doc,
            "filename": "first.md",
            "status": "indexed",
        }
        assert indexed["event"]["chunk_count"] >= 1
        last_seen = indexed["id"]

    # Offline: another upload, plus one by a different user that must never be delivered here.
    missed = upload(api, token, "second.md", b"# Second\n\nUploaded while the user was away.")
    upload(api, other, "other.md", b"# Other\n\nSomeone else's document.")

    with api.websocket_connect("/api/v1/notifications/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "auth", "token": token, "last_id": last_seen})
        assert ws.receive_json() == {"type": "ready", "last_id": last_seen}
        replayed = next_notifications(ws, 2)
        assert [m["event"]["status"] for m in replayed] == ["processing", "indexed"]
        assert {m["event"]["document_id"] for m in replayed} == {missed}


def test_failed_processing_is_notified(api: TestClient, emails: list[str]) -> None:
    token = signup(api, emails)
    with api.websocket_connect("/api/v1/notifications/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "auth", "token": token, "last_id": None})
        ws.receive_json()
        upload(api, token, "blank.md", b"\n\n   \n")  # passes upload checks, has no text
        _, failed = next_notifications(ws, 2)
        assert failed["event"]["status"] == "failed"
        assert failed["event"]["error"] == "No text found"


def test_rejects_bad_token_and_foreign_origin(api: TestClient) -> None:
    with api.websocket_connect("/api/v1/notifications/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "auth", "token": "not-a-jwt", "last_id": None})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4401

    with (
        pytest.raises(WebSocketDisconnect) as refused,
        api.websocket_connect(
            "/api/v1/notifications/ws", headers={"origin": "https://evil.example"}
        ),
    ):
        pass
    assert refused.value.code == 4403


async def test_blocking_read_outlasts_the_library_default_timeout() -> None:
    """redis-py 8 times reads out after 5 s by default; the WebSocket's XREAD waits up to
    20 s. The app's client must not time out while waiting (it did on Railway)."""
    await service.connect(attempts=1)
    assert service.state.client is not None
    try:
        notifier = RedisNotifier(service.state.client, retention_seconds=60, max_per_user=10)
        assert await notifier.read(uuid.uuid4(), "$", block_ms=6000) == []  # > 5 s, no error
    finally:
        await service.close()


def test_read_timeout_exceeds_the_websocket_wait() -> None:
    from app.api.routes.notifications import IDLE_PING_MS

    assert service.READ_TIMEOUT_S * 1000 > IDLE_PING_MS
