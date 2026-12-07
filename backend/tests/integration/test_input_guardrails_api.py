"""Spec 010 through the chat endpoint: redaction reaches neither model nor database, rejected
questions never start a stream, and the per-user rate limit answers 429."""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.db.models import ChatMessage, User
from app.db.session import SessionFactory
from app.llm import chat as chat_module
from app.llm import embeddings as embeddings_module
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.main import app
from app.notifications import service as notifications

FAKE_KEY = "sk-" + "proj-" + "Z9y8X7w6" * 4


async def signup(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    email = f"guard-{uuid.uuid4().hex[:10]}@example.com"
    emails.append(email)
    response = await client.post(
        "/api/v1/auth/signup", json={"email": email, "password": "s3cret-pass"}
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def auth(headers: dict[str, str]) -> dict[str, str]:
    return headers


def sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in body.strip().split("\n\n"):
        name, data = "message", ""
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        if data:
            events.append((name, json.loads(data)))
    return events


@pytest.fixture
def fakes() -> tuple[FakeEmbedder, FakeChatModel]:
    embedder = FakeEmbedder(model=f"fake-{uuid.uuid4().hex[:8]}")
    chat_model = FakeChatModel(answer="An answer [1].")
    embeddings_module._embedder = embedder
    chat_module._chat_model = chat_model
    return embedder, chat_model


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def emails() -> AsyncIterator[list[str]]:
    created: list[str] = []
    yield created
    async with SessionFactory() as session, session.begin():
        await session.execute(delete(User).where(User.email.in_(created)))


async def new_session(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post("/api/v1/chat/sessions", headers=headers, json={})
    return str(response.json()["id"])


async def test_secrets_are_redacted_before_model_and_database(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    embedder, chat_model = fakes
    user = await signup(client, emails)
    sid = await new_session(client, auth(user))

    response = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers=auth(user),
        json={"content": f"my key {FAKE_KEY} stopped​ working"},
    )
    events = sse_events(response.text)
    first = events[0][1]
    assert first["content"] == "my key [redacted] stopped working"
    assert first["guardrails"] == ["secret_redacted"]

    _, sent = chat_model.requests[-1]
    assert FAKE_KEY not in str(sent)  # not sent to Claude
    assert all(FAKE_KEY not in text for call in embedder.calls for text in call)  # nor embedded
    async with SessionFactory() as session:
        stored = (
            (
                await session.execute(
                    select(ChatMessage.content).where(ChatMessage.session_id == uuid.UUID(sid))
                )
            )
            .scalars()
            .all()
        )
    assert stored
    assert all(FAKE_KEY not in text for text in stored)  # nor stored


async def test_rejected_questions_never_start_a_stream(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    _, chat_model = fakes
    user = await signup(client, emails)
    sid = await new_session(client, auth(user))
    calls = len(chat_model.requests)

    blank = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages", headers=auth(user), json={"content": "​ \n"}
    )
    assert blank.status_code == 422
    assert blank.json()["detail"] == "Type a question first."

    too_long = "x" * (settings.CHAT_MAX_QUESTION_CHARS + 1)
    long_response = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages", headers=auth(user), json={"content": too_long}
    )
    assert long_response.status_code == 422
    assert "limit is 4,000" in long_response.json()["detail"]
    assert len(chat_model.requests) == calls  # no model was called


@pytest.fixture
async def redis_connected() -> AsyncIterator[None]:
    """The API tests run without the app lifespan; connect the shared Redis client here."""
    await notifications.connect(attempts=1)
    yield
    await notifications.close()


async def test_questions_are_rate_limited_per_user(
    client: httpx.AsyncClient,
    emails: list[str],
    fakes: tuple[FakeEmbedder, FakeChatModel],
    redis_connected: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "CHAT_RATE_LIMIT_PER_MINUTE", 2)
    alice, bob = await signup(client, emails), await signup(client, emails)
    sid = await new_session(client, auth(alice))

    statuses = []
    for n in range(3):
        response = await client.post(
            f"/api/v1/chat/sessions/{sid}/messages", headers=auth(alice), json={"content": f"q{n}"}
        )
        statuses.append(response.status_code)
    assert statuses == [200, 200, 429]
    assert "2 questions a minute" in response.json()["detail"]
    assert 1 <= int(response.headers["retry-after"]) <= 60

    # Limits are per user: Bob is unaffected.
    bob_sid = await new_session(client, auth(bob))
    ok = await client.post(
        f"/api/v1/chat/sessions/{bob_sid}/messages", headers=auth(bob), json={"content": "hi"}
    )
    assert ok.status_code == 200
