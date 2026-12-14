"""Spec 019: upload a failed file again; reuse the processing of a file the class already has."""

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from app.access import search_scope_for
from app.db.models import Chunk, Document, DocumentStatus
from app.db.session import SessionFactory
from app.llm.chat import FakeChatModel
from app.llm.embeddings import EmbeddingError, EmbeddingResult, FakeEmbedder, InputType
from app.llm.moderation import FAKE_FLAG_MARKER, FakeModerator
from app.retrieval.hybrid import HybridRetriever
from tests.integration import support
from tests.integration.support import GRADE_9, auth

Fakes = tuple[FakeEmbedder, FakeChatModel, FakeModerator]


def note(word: str) -> bytes:
    return f"# Forces {word}\n\nThe {word} force pulls objects together.\n".encode()


async def upload(client: httpx.AsyncClient, who: dict[str, str], **files: bytes) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/classes/{support.DEFAULT[0].classes[GRADE_9]}/batches",
        data={"name": "Spec 019"},
        files=[("files", (name, body)) for name, body in files.items()],
        headers=auth(who),
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def document(document_id: str) -> Document:
    async with SessionFactory() as session:
        found = await session.get(Document, uuid.UUID(document_id))
        assert found is not None
        return found


async def chunks(document_id: str) -> list[Chunk]:
    async with SessionFactory() as session:
        rows = await session.execute(
            select(Chunk)
            .where(Chunk.document_id == uuid.UUID(document_id))
            .order_by(Chunk.chunk_index)
        )
        return list(rows.scalars().all())


@pytest.fixture
def failing(fakes: Fakes, monkeypatch: pytest.MonkeyPatch) -> dict[str, bool]:
    """Make the embedder fail while `switch["on"]` is True."""
    embedder = fakes[0]
    real = embedder.embed
    switch = {"on": True}

    async def embed(texts: list[str], input_type: InputType) -> EmbeddingResult:
        if switch["on"]:
            raise EmbeddingError("Embedding service unavailable")
        return await real(texts, input_type)

    monkeypatch.setattr(embedder, "embed", embed)
    return switch


async def teacher_of_grade_9(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    return await support.signup(client, emails, prefix="t", role="teacher", grades=(GRADE_9,))


async def test_failed_file_can_be_uploaded_again_in_place(
    client: httpx.AsyncClient, emails: list[str], failing: dict[str, bool]
) -> None:
    """AC-1: same bytes retry; other bytes replace; the file stays in its upload."""
    teacher = await teacher_of_grade_9(client, emails)
    word = uuid.uuid4().hex[:8]
    out = await upload(client, teacher, **{"a.md": note(word), "b.md": note(word + "b")})
    first, second = (f["document"]["id"] for f in out["files"])
    assert (await document(first)).status == DocumentStatus.failed.value
    failing["on"] = False

    retried = await client.put(
        f"/api/v1/documents/{first}/file",
        files={"file": ("a.md", note(word))},
        headers=auth(teacher),
    )
    assert retried.status_code == 202, retried.text
    assert retried.json()["status"] == DocumentStatus.pending.value
    assert (await document(first)).status == DocumentStatus.indexed.value

    replaced = await client.put(
        f"/api/v1/documents/{second}/file",
        files={"file": ("b2.md", note(word + "c"))},
        headers=auth(teacher),
    )
    assert replaced.status_code == 202, replaced.text
    again = await document(second)
    assert again.status == DocumentStatus.indexed.value
    assert str(again.batch_id) == out["batch"]["id"]


async def test_new_upload_retries_a_failed_file(
    client: httpx.AsyncClient, emails: list[str], failing: dict[str, bool]
) -> None:
    """AC-2: no second document; the failed one moves into the new upload."""
    teacher = await teacher_of_grade_9(client, emails)
    body = note(uuid.uuid4().hex[:8])
    (failed_id,) = (
        f["document"]["id"] for f in (await upload(client, teacher, **{"x.md": body}))["files"]
    )
    assert (await document(failed_id)).status == DocumentStatus.failed.value
    failing["on"] = False

    out = await upload(client, teacher, **{"renamed.md": body})
    (result,) = out["files"]
    assert result["error"] is None
    assert result["document"]["id"] == failed_id
    assert "Retrying" in result["note"]
    moved = await document(failed_id)
    assert moved.status == DocumentStatus.indexed.value
    assert moved.filename == "renamed.md"
    assert str(moved.batch_id) == out["batch"]["id"]
    async with SessionFactory() as session:
        same = await session.execute(
            select(Document.id).where(Document.content_hash == moved.content_hash)
        )
        assert len(same.all()) == 1


async def test_same_content_under_another_name_is_copied(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-3, AC-6, AC-7: accepted, ready without processing, one passage in search, and
    independent of the original."""
    embedder, _, moderator = fakes
    teacher = await teacher_of_grade_9(client, emails)
    student = await support.signup(client, emails, prefix="s")
    word = uuid.uuid4().hex[:8]
    body = note(word)
    (original,) = (
        f["document"]["id"] for f in (await upload(client, teacher, **{"one.md": body}))["files"]
    )
    assert (await document(original)).status == DocumentStatus.indexed.value
    checks, embeds = len(moderator.calls), len(embedder.calls)

    out = await upload(client, teacher, **{"two.md": body})
    (result,) = out["files"]
    assert result["error"] is None
    assert "Same content as “one.md”" in result["note"]
    copy_id = result["document"]["id"]
    assert copy_id != original
    copy = await document(copy_id)
    assert copy.status == DocumentStatus.indexed.value
    assert copy.review == {"flagged": False, "copied_from": original}
    assert (len(moderator.calls), len(embedder.calls)) == (checks, embeds)  # nothing redone
    source, copied = await chunks(original), await chunks(copy_id)
    assert [c.content for c in copied] == [c.content for c in source]
    assert [list(c.embedding) for c in copied] == [list(c.embedding) for c in source]
    assert {(c.owner_id, c.class_id) for c in copied} == {(copy.owner_id, copy.class_id)}

    retriever = HybridRetriever(embedder, SessionFactory)
    async with SessionFactory() as session:
        scope = await search_scope_for(session, uuid.UUID(student["id"]))
    found = await retriever.branches(scope, f"{word} force")
    ours = [h for h in found.bm25 if word in h.content]
    assert len(ours) == 1  # two files, one passage

    deleted = await client.delete(f"/api/v1/documents/{original}", headers=auth(teacher))
    assert deleted.status_code == 204
    assert len(await chunks(copy_id)) == len(copied)
    found = await retriever.branches(scope, f"{word} force")
    assert [str(h.document_id) for h in found.bm25 if word in h.content] == [copy_id]


async def test_same_name_and_same_upload_are_still_refused(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    """AC-4."""
    teacher = await teacher_of_grade_9(client, emails)
    body = note(uuid.uuid4().hex[:8])
    await upload(client, teacher, **{"Same.md": body})
    (result,) = (await upload(client, teacher, **{"same.MD": body}))["files"]
    assert result["error"] == "Already in this class as “Same.md”."
    other = note(uuid.uuid4().hex[:8])
    files = (await upload(client, teacher, **{"p.md": other, "q.md": other}))["files"]
    assert files[0]["error"] is None
    assert files[1]["error"] == "Same file as “p.md”."


async def test_held_or_rejected_content_is_refused(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    """AC-5: another name never skips the content check."""
    teacher = await teacher_of_grade_9(client, emails)
    body = f"# Notes {uuid.uuid4().hex[:8]}\n\n{FAKE_FLAG_MARKER} text.\n".encode()
    (held,) = (
        f["document"]["id"] for f in (await upload(client, teacher, **{"h.md": body}))["files"]
    )
    assert (await document(held)).status == DocumentStatus.pending_verification.value
    (result,) = (await upload(client, teacher, **{"h2.md": body}))["files"]
    assert result["error"] == "Same content as “h.md”, which is waiting for review."
    assert result["existing_id"] == held

    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(Document)
            .where(Document.id == uuid.UUID(held))
            .values(status=DocumentStatus.rejected.value)
        )
    (result,) = (await upload(client, teacher, **{"h3.md": body}))["files"]
    assert result["error"] == "Same content as “h.md”, which was rejected."
