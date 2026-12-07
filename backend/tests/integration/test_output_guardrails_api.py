"""Spec 011 through the chat endpoint: the checked answer is what's stored, a `guardrail` event
comes before `done`, and clean answers produce no guardrail event."""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, select

from app.db.models import ChatMessage, User
from app.db.session import SessionFactory
from app.guardrails.output.answer import UNCITED_NOTICE
from app.llm import chat as chat_module
from app.llm import embeddings as embeddings_module
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.main import app

FAKE_KEY = "sk-" + "proj-" + "Z9y8X7w6" * 4
NOTES = b"# Refunds\n\nRefunds are allowed within 30 days of purchase if the product is unused.\n"


@pytest.fixture
def embedder() -> FakeEmbedder:
    fake = FakeEmbedder(model=f"fake-{uuid.uuid4().hex[:8]}")
    embeddings_module._embedder = fake
    return fake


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


async def user_with_notes(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    email = f"out-{uuid.uuid4().hex[:10]}@example.com"
    emails.append(email)
    token = (
        await client.post("/api/v1/auth/signup", json={"email": email, "password": "s3cret-pass"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    up = await client.post("/api/v1/documents", headers=headers, files={"file": ("n.md", NOTES)})
    assert up.status_code == 202, up.text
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


async def ask(
    client: httpx.AsyncClient, headers: dict[str, str], answer: str
) -> tuple[list[tuple[str, dict[str, Any]]], str]:
    chat_module._chat_model = FakeChatModel(answer=answer)
    sid = (await client.post("/api/v1/chat/sessions", headers=headers, json={})).json()["id"]
    response = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages", headers=headers, json={"content": "refunds?"}
    )
    async with SessionFactory() as session:
        stored = (
            await session.execute(
                select(ChatMessage.content).where(
                    ChatMessage.session_id == uuid.UUID(sid), ChatMessage.role == "assistant"
                )
            )
        ).scalar_one()
    return sse_events(response.text), stored


async def test_changed_answer_is_stored_and_announced_before_done(
    client: httpx.AsyncClient, emails: list[str], embedder: FakeEmbedder
) -> None:
    headers = await user_with_notes(client, emails)
    events, stored = await ask(
        client, headers, f"Refunds take 30 days [1]. Key {FAKE_KEY} works [9]."
    )
    names = [name for name, _ in events]
    assert names[-2:] == ["guardrail", "done"]
    guardrail = events[-2][1]
    assert guardrail["flags"] == ["secret_redacted", "invalid_citations_removed"]
    assert guardrail["content"] == "Refunds take 30 days [1]. Key [redacted] works."
    assert guardrail["notice"]
    assert stored == guardrail["content"]  # the checked answer is what's saved


async def test_uncited_answer_gets_a_notice_but_keeps_its_text(
    client: httpx.AsyncClient, emails: list[str], embedder: FakeEmbedder
) -> None:
    headers = await user_with_notes(client, emails)
    answer = "Refund rules usually depend on the shop and the country you bought in. " * 4
    events, stored = await ask(client, headers, answer.strip())
    guardrail = dict(events)["guardrail"]
    assert guardrail == {"content": None, "flags": ["uncited"], "notice": UNCITED_NOTICE}
    assert stored == answer.strip()


async def test_clean_answers_have_no_guardrail_event(
    client: httpx.AsyncClient, emails: list[str], embedder: FakeEmbedder
) -> None:
    headers = await user_with_notes(client, emails)
    events, stored = await ask(client, headers, "Refunds are allowed within 30 days [1].")
    assert "guardrail" not in [name for name, _ in events]
    assert stored == "Refunds are allowed within 30 days [1]."
