"""Spec 017: subjects on uploads, and questions narrowed to a class, subject or chapter."""

import json
import uuid
from typing import Any

import httpx
from sqlalchemy import select, text

from app.access import search_scope
from app.chat.prompt import TOPIC_EMPTY_REPLY
from app.db.models import Chunk, Document, DocumentStatus, User
from app.db.repositories.documents import DocumentRepository, Topic
from app.db.repositories.search import SearchRepository
from app.db.session import SessionFactory
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.llm.moderation import FakeModerator
from tests.integration import support
from tests.integration.support import GRADE_9, GRADE_10, auth

Fakes = tuple[FakeEmbedder, FakeChatModel, FakeModerator]


def note(title: str, body: str) -> bytes:
    return f"# {title}\n\n{body} {uuid.uuid4().hex}\n".encode()


async def upload(
    client: httpx.AsyncClient,
    who: dict[str, str],
    class_id: uuid.UUID,
    subject: str | None,
    **files: bytes,
) -> dict[str, Any]:
    data = {"name": "Term 1"} | ({"subject": subject} if subject is not None else {})
    response = await client.post(
        f"/api/v1/classes/{class_id}/batches",
        data=data,
        files=[("files", (f"{n}.md", body)) for n, body in files.items()],
        headers=auth(who),
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def ids(body: dict[str, Any]) -> list[str]:
    return [f["document"]["id"] for f in body["files"]]


async def ask(
    client: httpx.AsyncClient, who: dict[str, str], question: str, topic: dict[str, str] | None
) -> str:
    chat = (await client.post("/api/v1/chat/sessions", json={}, headers=auth(who))).json()
    response = await client.post(
        f"/api/v1/chat/sessions/{chat['id']}/messages",
        json={"content": question, "topic": topic},
        headers=auth(who),
    )
    assert response.status_code == 200, response.text
    return response.text


def cited(stream: str) -> set[str]:
    """Document ids in the `sources` event."""
    for block in stream.replace("\r\n", "\n").split("\n\n"):
        if "event: sources" in block:
            data = next(line[5:] for line in block.splitlines() if line.startswith("data:"))
            return {s["document_id"] for s in json.loads(data)["sources"]}
    raise AssertionError("no sources event")


async def test_subject_on_upload_and_edit(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-1 and AC-2."""
    grade9 = support.DEFAULT[0].classes[GRADE_9]
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    other = await support.signup(client, emails, prefix="t", role="teacher", grades=(GRADE_10,))
    student = await support.signup(client, emails, prefix="s")
    subject = f"Moral  Science {uuid.uuid4().hex[:6]}"
    tidy = " ".join(subject.split())
    first = await upload(client, teacher, grade9, f" {subject} ", a=note("A", "a"))
    assert first["batch"]["subject"] == tidy
    again = await upload(client, teacher, grade9, tidy.upper(), b=note("B", "b"))
    assert again["batch"]["subject"] == tidy  # the class's spelling wins
    blank = await upload(client, teacher, grade9, None, c=note("C", "c"))
    assert blank["batch"]["subject"] is None

    path = f"/api/v1/batches/{blank['batch']['id']}"
    changed = await client.patch(path, json={"subject": tidy.lower()}, headers=auth(teacher))
    assert changed.json()["subject"] == tidy
    cleared = await client.patch(path, json={"subject": " "}, headers=auth(teacher))
    assert cleared.json()["subject"] is None
    too_long = await client.patch(path, json={"subject": "x" * 81}, headers=auth(teacher))
    assert too_long.status_code == 422
    for who, code in ((other, 404), (student, 403)):
        denied = await client.patch(path, json={"subject": "Art"}, headers=auth(who))
        assert denied.status_code == code


async def test_topics_list_ready_files_in_scope(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-3: each person's classes, ready files only, with subjects."""
    school = support.DEFAULT[0]
    grade9, grade10 = school.classes[GRADE_9], school.classes[GRADE_10]
    teacher = await support.signup(
        client, emails, prefix="t", role="teacher", grades=(GRADE_9, GRADE_10)
    )
    student = await support.signup(client, emails, prefix="s")
    science = await upload(
        client, teacher, grade9, "Science", one=note("Cells", "x"), two=note("Tides", "y")
    )
    maths = await upload(client, teacher, grade10, "Maths", three=note("Algebra", "z"))
    held = ids(science)[1]
    async with SessionFactory() as session, session.begin():
        document = await session.get(Document, uuid.UUID(held))
        assert document is not None
        document.status = DocumentStatus.pending_verification.value

    async def chapters(who: dict[str, str]) -> dict[str, dict[str, tuple[str, str | None]]]:
        listed = (await client.get("/api/v1/documents/topics", headers=auth(who))).json()
        return {
            c["class_id"]: {d["id"]: (d["title"], d["subject"]) for d in c["chapters"]}
            for c in listed
        }

    mine = await chapters(student)
    assert set(mine) == {str(grade9)}
    assert mine[str(grade9)][ids(science)[0]] == ("Cells", "Science")
    assert held not in mine[str(grade9)]
    taught = await chapters(teacher)
    assert set(taught) == {str(grade9), str(grade10)}
    assert taught[str(grade10)][ids(maths)[0]] == ("Algebra", "Maths")
    assert held not in taught[str(grade9)]  # nothing to search in it, its uploader included


async def test_question_is_narrowed_in_both_branches(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-4 and AC-5: any combination, inside BM25 and vector search, never wider."""
    embedder, _, _ = fakes
    school = support.DEFAULT[0]
    grade9, grade10 = school.classes[GRADE_9], school.classes[GRADE_10]
    teacher = await support.signup(
        client, emails, prefix="t", role="teacher", grades=(GRADE_9, GRADE_10)
    )
    student = await support.signup(client, emails, prefix="s")
    bio = f"Biology {uuid.uuid4().hex[:6]}"
    cells, plants = ids(
        await upload(
            client,
            teacher,
            grade9,
            bio,
            cells=note("Cells", "Zorblax energy in cells."),
            plants=note("Plants", "Zorblax energy in plants."),
        )
    )
    (stars,) = ids(
        await upload(client, teacher, grade9, None, stars=note("Stars", "Zorblax energy in stars."))
    )
    (tenth,) = ids(
        await upload(client, teacher, grade10, bio, tenth=note("Ten", "Zorblax energy in ten."))
    )

    async def found(who: dict[str, str], topic: dict[str, str] | None) -> set[str]:
        # Vector search also returns unrelated files of the shared test class: look at ours.
        return cited(await ask(client, who, "zorblax energy", topic)) & {
            cells,
            plants,
            stars,
            tenth,
        }

    assert await found(student, None) == {cells, plants, stars}
    assert await found(student, {}) == {cells, plants, stars}
    assert await found(student, {"subject": bio.upper()}) == {cells, plants}
    assert await found(student, {"document_id": stars}) == {stars}
    assert await found(student, {"subject": bio, "document_id": stars}) == set()
    assert await found(teacher, {"subject": bio}) == {cells, plants, tenth}
    assert await found(teacher, {"subject": bio, "class_id": str(grade10)}) == {tenth}
    # Another class, or a file in it, is nothing to this student.
    assert await found(student, {"class_id": str(grade10)}) == set()
    assert await found(student, {"document_id": tenth}) == set()

    async with SessionFactory() as session, session.begin():
        user = (
            await session.execute(select(User).where(User.email == student["email"]))
        ).scalar_one()
        stored = (
            await session.execute(
                select(Chunk.embedding).where(Chunk.document_id == uuid.UUID(cells)).limit(1)
            )
        ).scalar_one()
        scope = await search_scope(session, user)
        picked = await DocumentRepository(session).topic_document_ids(scope, Topic(subject=bio))
        assert {str(i) for i in picked} == {cells, plants}
        search = SearchRepository(session)
        narrow = scope.narrowed(picked)
        bm25 = await search.bm25(narrow, "zorblax", 20)
        vector = await search.vector(narrow, list(stored), 20, embedder.model)
        assert {str(h.document_id) for h in bm25} == {cells, plants}
        assert {str(h.document_id) for h in vector} == {cells, plants}
        # Even a forged id list stays inside the person's scope.
        forged = scope.narrowed((uuid.UUID(tenth),))
        assert await search.bm25(forged, "zorblax", 20) == []
        assert await search.vector(forged, list(stored), 20, embedder.model) == []

        # Rule 4: the picked ids are part of the BM25 scan, not a filter after the top-k cut.
        plan = await session.execute(
            text(
                "EXPLAIN (FORMAT JSON) SELECT c.id FROM chunks c WHERE c.content ||| 'zorblax' "
                "AND (c.owner_id = :o OR c.class_id = ANY(CAST(:c AS uuid[]))) AND c.is_current "
                "AND c.document_id = ANY(CAST(:d AS uuid[])) "
                "ORDER BY pdb.score(c.id) DESC LIMIT 5"
            ),
            {"o": user.id, "c": [grade9], "d": list(picked)},
        )
        plan_text = json.dumps(plan.scalar_one())
        assert "ParadeDB" in plan_text
        assert '\\"document_id\\"' in plan_text


async def test_empty_pick_never_calls_the_model(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-6."""
    embedder, chat_model, _ = fakes
    grade9 = support.DEFAULT[0].classes[GRADE_9]
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    student = await support.signup(client, emails, prefix="s")
    (doc,) = ids(await upload(client, teacher, grade9, "Art", art=note("Art", "Paint.")))
    embedder.calls.clear()
    empty = await ask(client, student, "anything?", {"subject": "No such subject"})
    assert TOPIC_EMPTY_REPLY in empty
    assert "topic_empty" in empty
    assert not embedder.calls

    # A file whose vectors are from another model and whose words don't match: no passages.
    embedder.model = f"other-{uuid.uuid4().hex[:6]}"
    nothing = await ask(client, student, "zxqvbn", {"document_id": doc})
    assert "in the topic you picked, so I won't guess" in nothing
    assert "nothing_found" in nothing
    assert chat_model.requests == []
