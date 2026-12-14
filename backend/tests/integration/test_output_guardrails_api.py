"""Spec 011 through the chat endpoint: the checked answer is what's stored, a `guardrail` event
comes before `done`, and clean answers produce no guardrail event."""

import json
import uuid
from typing import Any

import httpx
from sqlalchemy import select

from app.db.models import ChatMessage
from app.db.session import SessionFactory
from app.guardrails.output.answer import UNCITED_NOTICE
from app.llm import chat as chat_module
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.llm.moderation import FakeModerator
from tests.integration import support
from tests.integration.support import GRADE_9, auth

FAKE_KEY = "sk-" + "proj-" + "Z9y8X7w6" * 4
NOTES = b"# Refunds\n\nRefunds are allowed within 30 days of purchase if the product is unused.\n"


Fakes = tuple[FakeEmbedder, FakeChatModel, FakeModerator]


async def user_with_notes(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    """An approved Grade 9 student whose class has the refund notes (uploaded by a teacher)."""
    teacher = await support.signup(client, emails, prefix="t", role="teacher", grades=(GRADE_9,))
    body = NOTES + f"Reference {uuid.uuid4().hex}.\n".encode()
    up = await client.post(
        f"/api/v1/classes/{support.DEFAULT[0].classes[GRADE_9]}/batches",
        data={"name": "Output guardrails"},
        files=[("files", (f"n-{uuid.uuid4().hex[:6]}.md", body))],
        headers=auth(teacher),
    )
    assert up.status_code == 201, up.text
    return auth(await support.signup(client, emails, prefix="out"))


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
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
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
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    headers = await user_with_notes(client, emails)
    answer = "Refund rules usually depend on the shop and the country you bought in. " * 4
    events, stored = await ask(client, headers, answer.strip())
    guardrail = dict(events)["guardrail"]
    assert guardrail == {"content": None, "flags": ["uncited"], "notice": UNCITED_NOTICE}
    assert stored == answer.strip()


async def test_clean_answers_have_no_guardrail_event(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    headers = await user_with_notes(client, emails)
    events, stored = await ask(client, headers, "Refunds are allowed within 30 days [1].")
    assert "guardrail" not in [name for name, _ in events]
    assert stored == "Refunds are allowed within 30 days [1]."
