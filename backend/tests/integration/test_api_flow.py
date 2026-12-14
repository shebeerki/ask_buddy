"""End to end against a real ParadeDB at migration head, with fake embedding and chat models.
Each test signs up its own users and deletes them afterwards (cascades remove their rows)."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select, update

from app.config import settings
from app.db.models import Chunk, Document, DocumentStatus, EmbeddingCache, LlmUsage, User
from app.db.session import SessionFactory
from app.ingestion.service import IngestionService, recover_and_reindex
from app.llm import chat as chat_module
from app.llm import embeddings as embeddings_module
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.main import app
from tests.integration import support

MARKDOWN = b"""# Refund Policy

## Eligibility
Customers can request a refund within 30 days of purchase if the product is unused.

## Process
Email support with the order number. Refunds are paid to the original payment method.
"""


@pytest.fixture
def fakes() -> tuple[FakeEmbedder, FakeChatModel]:
    embedder = FakeEmbedder(model=f"fake-{uuid.uuid4().hex[:8]}")  # fresh cache namespace
    chat_model = FakeChatModel(answer="Refunds are allowed within 30 days [1].")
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
    return await support.signup(client, emails, role="teacher")


def auth(headers: dict[str, str]) -> dict[str, str]:
    return {"Authorization": headers["Authorization"]}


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


async def test_auth_flow(client: httpx.AsyncClient, emails: list[str]) -> None:
    user = await signup(client, emails)
    again = await client.post(
        "/api/v1/auth/signup",
        json={"email": user["email"].upper(), "password": "another-pass", **support.profile()},
    )
    assert again.status_code == 409  # emails are case-insensitive

    wrong = await client.post(
        "/api/v1/auth/login", json={"email": user["email"], "password": "nope-nope"}
    )
    assert wrong.status_code == 401
    ok = await client.post(
        "/api/v1/auth/login", json={"email": user["email"], "password": "s3cret-pass"}
    )
    assert ok.status_code == 200
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {ok.json()['access_token']}"}
    )
    assert me.json()["email"] == user["email"]
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    bad = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer junk"})
    assert bad.status_code == 401


async def test_upload_index_search_and_isolation(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    embedder, _ = fakes
    alice, bob = await signup(client, emails), await signup(client, emails)

    up = await client.post(
        "/api/v1/documents", headers=auth(alice), files={"file": ("refunds.md", MARKDOWN)}
    )
    assert up.status_code == 202, up.text
    assert up.json()["status"] == "pending"
    doc_id = up.json()["id"]

    # The background task has run by the time the ASGI call returns.
    got = await client.get(f"/api/v1/documents/{doc_id}", headers=auth(alice))
    assert got.json()["status"] == "indexed", got.json()
    assert got.json()["chunk_count"] >= 2
    assert got.json()["title"] == "Refund Policy"

    dup = await client.post(
        "/api/v1/documents", headers=auth(alice), files={"file": ("copy.md", MARKDOWN)}
    )
    assert dup.status_code == 409
    assert dup.json()["existing_id"] == doc_id

    # Bob may upload the same file; he sees only his own documents, never Alice's.
    assert (
        await client.post(
            "/api/v1/documents", headers=auth(bob), files={"file": ("mine.md", MARKDOWN)}
        )
    ).status_code == 202
    bob_list = (await client.get("/api/v1/documents", headers=auth(bob))).json()
    assert bob_list["total"] == 1
    assert bob_list["items"][0]["filename"] == "mine.md"
    assert (await client.get(f"/api/v1/documents/{doc_id}", headers=auth(bob))).status_code == 404

    # The second upload reused every vector from the cache: no new embedding call for it.
    assert len(embedder.calls) == 1

    async with SessionFactory() as session:
        alice_id = (
            await session.execute(select(User.id).where(User.email == alice["email"]))
        ).scalar_one()
        bob_id = (
            await session.execute(select(User.id).where(User.email == bob["email"]))
        ).scalar_one()
        usage = (
            await session.execute(
                select(func.count()).where(
                    LlmUsage.user_id == alice_id, LlmUsage.kind == "embed_document"
                )
            )
        ).scalar_one()
        assert usage == 1

    # AC-3 / AC-4: both indexes answer, and only within the owner's chunks.
    from app.db.repositories.search import SearchRepository, SearchScope

    async with SessionFactory() as session, session.begin():
        search = SearchRepository(session)
        hits = await search.bm25(
            SearchScope(alice_id), "refunded", 10
        )  # stemmed: refunded -> refund
        assert hits
        assert {str(h.document_id) for h in hits} == {doc_id}
        own = hits[0]
        stored = (
            await session.execute(select(Chunk.embedding).where(Chunk.id == own.chunk_id))
        ).scalar_one()
        vector_hits = await search.vector(SearchScope(alice_id), list(stored), 5, embedder.model)
        # Vectors from another model are never compared with this one (ADR 0014).
        assert await search.vector(SearchScope(alice_id), list(stored), 5, "another-model") == []
        assert vector_hits[0].chunk_id == own.chunk_id  # its own embedding is nearest
        assert all(str(h.document_id) == doc_id for h in vector_hits)
        bob_hits = await search.bm25(SearchScope(bob_id), "refunded", 10)
        assert all(str(h.document_id) != doc_id for h in bob_hits)


async def test_upload_rejections(
    client: httpx.AsyncClient,
    emails: list[str],
    fakes: tuple[FakeEmbedder, FakeChatModel],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = await signup(client, emails)
    h = auth(user)
    exe = await client.post("/api/v1/documents", headers=h, files={"file": ("a.exe", b"MZ..")})
    assert exe.status_code == 415
    spoof = await client.post("/api/v1/documents", headers=h, files={"file": ("a.pdf", b"MZ..")})
    assert spoof.status_code == 415
    empty = await client.post("/api/v1/documents", headers=h, files={"file": ("a.txt", b"")})
    assert empty.status_code == 422
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    big = await client.post(
        "/api/v1/documents", headers=h, files={"file": ("big.txt", b"a" * (1024 * 1024 + 1))}
    )
    assert big.status_code == 413
    listing = (await client.get("/api/v1/documents", headers=h)).json()
    assert listing["total"] == 0  # nothing stored for any rejection
    assert (await client.get("/api/v1/documents")).status_code == 401


async def test_chat_streams_saves_history_and_usage(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    _, chat_model = fakes
    alice, bob = await signup(client, emails), await signup(client, emails)
    await client.post(
        "/api/v1/documents", headers=auth(alice), files={"file": ("refunds.md", MARKDOWN)}
    )

    session = (await client.post("/api/v1/chat/sessions", headers=auth(alice), json={})).json()
    sid = session["id"]

    first = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers=auth(alice),
        json={"content": "How long do I have to ask for a refund?"},
    )
    assert first.status_code == 200
    assert first.headers["content-type"].startswith("text/event-stream")
    events = sse_events(first.text)
    names = [name for name, _ in events]
    assert names[0] == "user_message"
    assert names[1] == "sources"
    assert names[-1] == "done"
    assert names.count("delta") >= 3  # streamed word by word, not in one piece
    sources = events[1][1]["sources"]
    assert sources
    assert sources[0]["filename"] == "refunds.md"
    answer = "".join(d["text"] for n, d in events if n == "delta")
    assert answer == chat_model.answer
    assert events[0][1]["title"] == "How long do I have to ask for a refund?"

    # Follow-up: the earlier turn is sent as context.
    second = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers=auth(alice),
        json={"content": "And how is it paid?"},
    )
    assert sse_events(second.text)[-1][0] == "done"
    _, sent = chat_model.requests[-1]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"] == "How long do I have to ask for a refund?"
    # Spec 007: the earlier answer carries the cache breakpoint; the new question doesn't.
    marked: Any = sent[1]["content"]
    assert marked[0]["cache_control"] == {"type": "ephemeral"}
    assert isinstance(sent[2]["content"], str)

    detail = (await client.get(f"/api/v1/chat/sessions/{sid}", headers=auth(alice))).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][1]["sources"]
    assert detail["title"].startswith("How long")

    listing = (await client.get("/api/v1/chat/sessions", headers=auth(alice))).json()
    assert listing["items"][0]["id"] == sid

    totals = {t["kind"]: t for t in (await client.get("/api/v1/usage", headers=auth(alice))).json()}
    assert totals["chat"]["calls"] == 2
    assert totals["chat"]["output_tokens"] > 0
    assert {"cache_read_input_tokens", "cache_creation_input_tokens"} <= totals["chat"].keys()
    assert totals["embed_query"]["calls"] == 2

    # Another user can't read, post to, or delete this chat.
    assert (await client.get(f"/api/v1/chat/sessions/{sid}", headers=auth(bob))).status_code == 404
    post_other = await client.post(
        f"/api/v1/chat/sessions/{sid}/messages", headers=auth(bob), json={"content": "hi"}
    )
    assert post_other.status_code == 404
    assert (
        await client.delete(f"/api/v1/chat/sessions/{sid}", headers=auth(bob))
    ).status_code == 404

    assert (
        await client.delete(f"/api/v1/chat/sessions/{sid}", headers=auth(alice))
    ).status_code == 204
    assert (
        await client.get(f"/api/v1/chat/sessions/{sid}", headers=auth(alice))
    ).status_code == 404


async def test_reprocessing_uses_the_embedding_cache(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    embedder, _ = fakes
    user = await signup(client, emails)
    up = await client.post(
        "/api/v1/documents", headers=auth(user), files={"file": ("refunds.md", MARKDOWN)}
    )
    doc_id = uuid.UUID(up.json()["id"])
    calls = len(embedder.calls)

    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(Document)
            .where(Document.id == doc_id)
            .values(status=DocumentStatus.pending.value)
        )
    await IngestionService(embedder).process(doc_id)

    assert len(embedder.calls) == calls  # every vector came from embedding_cache
    async with SessionFactory() as session:
        status = (
            await session.execute(select(Document.status).where(Document.id == doc_id))
        ).scalar_one()
        cached = (
            await session.execute(
                select(func.count()).where(EmbeddingCache.embedding_model == embedder.model)
            )
        ).scalar_one()
    assert status == "indexed"
    assert cached >= 2


async def cache_size(model: str) -> int:
    async with SessionFactory() as session:
        result = await session.execute(
            select(func.count()).where(EmbeddingCache.embedding_model == model)
        )
        return int(result.scalar_one())


async def stored_path(doc_id: str) -> str:
    async with SessionFactory() as session:
        result = await session.execute(
            select(Document.storage_path).where(Document.id == uuid.UUID(doc_id))
        )
        return str(result.scalar_one())


async def test_view_replace_and_delete_keep_the_embedding_cache(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    embedder, _ = fakes
    alice, bob = await signup(client, emails), await signup(client, emails)
    up = await client.post(
        "/api/v1/documents", headers=auth(alice), files={"file": ("refunds.md", MARKDOWN)}
    )
    doc_id = up.json()["id"]
    first_chunks = (await client.get(f"/api/v1/documents/{doc_id}", headers=auth(alice))).json()[
        "chunk_count"
    ]

    # View: the exact bytes, inline, as plain text; nobody else can read it.
    view = await client.get(f"/api/v1/documents/{doc_id}/file", headers=auth(alice))
    assert view.status_code == 200
    assert view.content == MARKDOWN
    assert view.headers["content-type"].startswith("text/plain")
    assert view.headers["content-disposition"].startswith("inline")
    assert view.headers["x-content-type-options"] == "nosniff"
    assert (
        await client.get(f"/api/v1/documents/{doc_id}/file", headers=auth(bob))
    ).status_code == 404

    # Replace: only the changed passages are embedded; unchanged ones come from the cache.
    old_path = await stored_path(doc_id)
    cached_before = await cache_size(embedder.model)
    calls = len(embedder.calls)
    updated = (
        MARKDOWN + b"\n## Exceptions\nGift cards and downloadable software cannot be refunded.\n"
    )
    put = await client.put(
        f"/api/v1/documents/{doc_id}/file",
        headers=auth(alice),
        files={"file": ("refunds-v2.md", updated)},
    )
    assert put.status_code == 202, put.text
    got = (await client.get(f"/api/v1/documents/{doc_id}", headers=auth(alice))).json()
    assert got["status"] == "indexed"
    assert got["filename"] == "refunds-v2.md"
    assert got["chunk_count"] > first_chunks
    embedded = [t for batch in embedder.calls[calls:] for t in batch]
    assert 0 < len(embedded) < got["chunk_count"]
    assert all("Gift cards" in t or "Exceptions" in t for t in embedded)
    assert await cache_size(embedder.model) >= cached_before  # nothing removed from the cache
    assert not (await asyncio.to_thread(Path(old_path).exists))  # old file gone
    view = await client.get(f"/api/v1/documents/{doc_id}/file", headers=auth(alice))
    assert view.content == updated
    async with SessionFactory() as session:
        contents = (
            (
                await session.execute(
                    select(Chunk.content).where(Chunk.document_id == uuid.UUID(doc_id))
                )
            )
            .scalars()
            .all()
        )
    assert any("Gift cards" in c for c in contents)

    # The same bytes again: nothing to do. Another document's bytes: 409, like on upload.
    calls = len(embedder.calls)
    same = await client.put(
        f"/api/v1/documents/{doc_id}/file", headers=auth(alice), files={"file": ("x.md", updated)}
    )
    assert same.status_code == 202
    assert same.json()["status"] == "indexed"
    assert len(embedder.calls) == calls
    other = await client.post(
        "/api/v1/documents", headers=auth(alice), files={"file": ("other.md", b"# Other\n\nText.")}
    )
    clash = await client.put(
        f"/api/v1/documents/{doc_id}/file",
        headers=auth(alice),
        files={"file": ("o.md", b"# Other\n\nText.")},
    )
    assert clash.status_code == 409
    assert clash.json()["existing_id"] == other.json()["id"]
    assert (
        await client.put(
            f"/api/v1/documents/{doc_id}/file",
            headers=auth(bob),
            files={"file": ("b.md", b"# B\n\nx")},
        )
    ).status_code == 404

    # Delete: row, chunks and file go; embedding_cache stays.
    path = await stored_path(doc_id)
    cached = await cache_size(embedder.model)
    assert (
        await client.delete(f"/api/v1/documents/{doc_id}", headers=auth(bob))
    ).status_code == 404
    gone = await client.delete(f"/api/v1/documents/{doc_id}", headers=auth(alice))
    assert gone.status_code == 204
    assert (await client.get(f"/api/v1/documents/{doc_id}", headers=auth(alice))).status_code == 404
    assert (
        await client.get(f"/api/v1/documents/{doc_id}/file", headers=auth(alice))
    ).status_code == 404
    assert not (await asyncio.to_thread(Path(path).exists))
    async with SessionFactory() as session:
        left = (
            await session.execute(
                select(func.count())
                .select_from(Chunk)
                .where(Chunk.document_id == uuid.UUID(doc_id))
            )
        ).scalar_one()
    assert left == 0
    assert await cache_size(embedder.model) == cached

    # Re-uploading the deleted file costs no embedding calls.
    calls = len(embedder.calls)
    again = await client.post(
        "/api/v1/documents", headers=auth(alice), files={"file": ("refunds.md", updated)}
    )
    assert again.status_code == 202
    assert len(embedder.calls) == calls


class DeletingEmbedder(FakeEmbedder):
    """Deletes the document while its passages are being embedded."""

    def __init__(self, model: str, document_id: uuid.UUID):
        super().__init__(model=model)
        self.document_id = document_id

    async def embed(self, texts: list[str], input_type: Any) -> Any:
        async with SessionFactory() as session, session.begin():
            await session.execute(delete(Document).where(Document.id == self.document_id))
        return await super().embed(texts, input_type)


async def test_deleted_mid_processing_is_superseded_not_failed(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    user = await signup(client, emails)
    up = await client.post(
        "/api/v1/documents", headers=auth(user), files={"file": ("refunds.md", MARKDOWN)}
    )
    doc_id = uuid.UUID(up.json()["id"])
    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(Document)
            .where(Document.id == doc_id)
            .values(status=DocumentStatus.pending.value)
        )
    model = f"fake-{uuid.uuid4().hex[:8]}"  # empty cache: every passage is embedded
    await IngestionService(DeletingEmbedder(model, doc_id)).process(doc_id)  # no exception

    async with SessionFactory() as session:
        assert await session.get(Document, doc_id) is None
        chunks = (
            await session.execute(
                select(func.count()).select_from(Chunk).where(Chunk.document_id == doc_id)
            )
        ).scalar_one()
    assert chunks == 0


async def test_chat_history_window_is_trimmed_in_batches(
    client: httpx.AsyncClient,
    emails: list[str],
    fakes: tuple[FakeEmbedder, FakeChatModel],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec 007 AC-2 with a small window: up to 6 earlier messages, then the oldest are
    dropped 4 at a time, so the start stays put for two questions in a row."""
    _, chat_model = fakes
    # This user has no documents, so a citation would be removed by the output guardrails
    # (spec 011); a plain answer keeps the stored history equal to what the model wrote.
    chat_model.answer = "A short answer."
    monkeypatch.setattr(settings, "CHAT_HISTORY_MAX_MESSAGES", 6)
    monkeypatch.setattr(settings, "CHAT_HISTORY_KEEP_MESSAGES", 2)
    user = await signup(client, emails)
    # Without a searchable document the model isn't called at all (spec 003 AC-8a).
    await client.post(
        "/api/v1/documents", headers=auth(user), files={"file": ("refunds.md", MARKDOWN)}
    )
    sid = (await client.post("/api/v1/chat/sessions", headers=auth(user), json={})).json()["id"]

    questions_sent = []
    for n in range(1, 8):
        response = await client.post(
            f"/api/v1/chat/sessions/{sid}/messages", headers=auth(user), json={"content": f"q{n}"}
        )
        assert sse_events(response.text)[-1][0] == "done"
        _, sent = chat_model.requests[-1]
        contents: list[Any] = [m["content"] for m in sent[:-1]]
        earlier = [c if isinstance(c, str) else c[0]["text"] for c in contents]
        assert all(text == chat_model.answer for text in earlier[1::2])  # q, answer, q, answer
        questions_sent.append(earlier[0::2])

    assert questions_sent == [
        [],
        ["q1"],
        ["q1", "q2"],
        ["q1", "q2", "q3"],  # 6 earlier messages: the maximum
        ["q3", "q4"],  # 8 → first 4 dropped at once
        ["q3", "q4", "q5"],  # same start: the cached prefix is reused
        ["q5", "q6"],  # 12 → next 4 dropped
    ]


async def test_switching_embedding_model_reindexes_documents(
    client: httpx.AsyncClient, emails: list[str], fakes: tuple[FakeEmbedder, FakeChatModel]
) -> None:
    """ADR 0014: at startup, documents embedded by another model are queued and re-embedded.
    (`fakes` makes uploads use the first fake model.)"""
    user = await signup(client, emails)
    up = await client.post(
        "/api/v1/documents", headers=auth(user), files={"file": ("refunds.md", MARKDOWN)}
    )
    doc_id = uuid.UUID(up.json()["id"])

    new = FakeEmbedder(model=f"fake-new-{uuid.uuid4().hex[:8]}")
    queued = await recover_and_reindex(new)
    assert doc_id in queued
    for _ in range(100):  # the re-index runs as a background task
        async with SessionFactory() as session:
            models = set(
                (
                    await session.execute(
                        select(Chunk.embedding_model).where(Chunk.document_id == doc_id)
                    )
                ).scalars()
            )
            status = (
                await session.execute(select(Document.status).where(Document.id == doc_id))
            ).scalar_one()
        if models == {new.model} and status == "indexed":
            break
        await asyncio.sleep(0.05)
    assert models == {new.model}
    assert status == "indexed"
    assert new.calls  # embedded again with the new model

    # A second start finds nothing stale.
    assert doc_id not in await recover_and_reindex(new)
