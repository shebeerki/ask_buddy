"""Spec 003 AC-8a: with nothing to answer from, the model is never called, so it can't answer
from general knowledge. A fixed reply is streamed and saved, and no chat usage is recorded."""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select, update

from app.chat.prompt import NO_DOCUMENTS_REPLY, NOTHING_FOUND_REPLY, PROCESSING_REPLY
from app.db.models import ChatMessage, Document, DocumentStatus, LlmUsage, User
from app.db.session import SessionFactory
from app.llm import chat as chat_module
from app.llm import embeddings as embeddings_module
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.main import app

NOTES = b"# Refunds\n\nRefunds are allowed within 30 days of purchase if the product is unused.\n"


@pytest.fixture
def fakes() -> tuple[FakeEmbedder, FakeChatModel]:
    embedder = FakeEmbedder(model=f"fake-{uuid.uuid4().hex[:8]}")
    chat_model = FakeChatModel(answer="General knowledge answer.")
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


async def signup(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    email = f"nodocs-{uuid.uuid4().hex[:10]}@example.com"
    emails.append(email)
    response = await client.post(
        "/api/v1/auth/signup", json={"email": email, "password": "s3cret-pass"}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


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


async def ask(
    client: httpx.AsyncClient, headers: dict[str, str], question: str
) -> tuple[list[tuple[str, dict[str, Any]]], str]:
    sid = (await client.post("/api/v1/chat/sessions", headers=headers, json={})).json()["id"]
    response = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages", headers=headers, json={"content": question}
    )
    return sse_events(response.text), sid


async def assert_fixed_reply(
    events: list[tuple[str, dict[str, Any]]], sid: str, reply: str, reason: str
) -> None:
    assert [name for name, _ in events] == ["user_message", "sources", "delta", "done"]
    assert events[1][1] == {"sources": []}
    assert events[2][1]["text"] == reply
    assert events[3][1]["usage"] is None
    assert events[3][1]["reason"] == reason
    async with SessionFactory() as session:
        stored = (
            await session.execute(
                select(ChatMessage.content).where(
                    ChatMessage.session_id == uuid.UUID(sid), ChatMessage.role == "assistant"
                )
            )
        ).scalar_one()
        chat_usage = (
            await session.execute(
                select(func.count())
                .select_from(LlmUsage)
                .where(LlmUsage.session_id == uuid.UUID(sid), LlmUsage.kind == "chat")
            )
        ).scalar_one()
    assert stored == reply
    assert chat_usage == 0


async def test_no_documents_means_no_model_call(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    embedder, chat_model = fakes
    headers = await signup(client, emails)
    events, sid = await ask(client, headers, "What is the capital of France?")
    await assert_fixed_reply(events, sid, NO_DOCUMENTS_REPLY, "no_documents")
    assert chat_model.requests == []  # Claude was never asked
    assert embedder.calls == []  # nor was the question embedded


async def test_documents_still_processing_get_their_own_reply(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    _, chat_model = fakes
    headers = await signup(client, emails)
    up = await client.post("/api/v1/documents", headers=headers, files={"file": ("n.md", NOTES)})
    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(Document)
            .where(Document.id == uuid.UUID(up.json()["id"]))
            .values(status=DocumentStatus.processing.value)
        )
    events, sid = await ask(client, headers, "refunds?")
    await assert_fixed_reply(events, sid, PROCESSING_REPLY, "processing")
    assert chat_model.requests == []


async def test_no_matching_passages_means_no_model_call(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    _, chat_model = fakes
    headers = await signup(client, emails)
    await client.post("/api/v1/documents", headers=headers, files={"file": ("n.md", NOTES)})
    # Questions embedded by another model find no vectors (ADR 0014), and the made-up word
    # matches nothing in BM25: retrieval returns no passages.
    embeddings_module._embedder = FakeEmbedder(model=f"other-{uuid.uuid4().hex[:8]}")
    events, sid = await ask(client, headers, "zxqvbn")
    await assert_fixed_reply(events, sid, NOTHING_FOUND_REPLY, "nothing_found")
    assert chat_model.requests == []


async def test_questions_with_matching_passages_still_reach_the_model(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    _, chat_model = fakes
    headers = await signup(client, emails)
    await client.post("/api/v1/documents", headers=headers, files={"file": ("n.md", NOTES)})
    events, _ = await ask(client, headers, "How long do refunds take?")
    assert len(chat_model.requests) == 1
    assert events[1][1]["sources"]
    assert events[-1][1]["usage"] is not None
