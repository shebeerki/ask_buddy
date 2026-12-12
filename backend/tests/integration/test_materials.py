"""Spec 016: class materials in tracked batches, searched by the class only
(AC-13 to AC-18, AC-26)."""

import json
import uuid
import zipfile
from io import BytesIO

import httpx
from sqlalchemy import select, text

from app.access import search_scope
from app.db.models import Chunk, Document, DocumentStatus, User
from app.db.repositories.search import SearchRepository
from app.db.session import SessionFactory
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.llm.moderation import FakeModerator
from tests.integration import support
from tests.integration.support import GRADE_9, GRADE_10, auth

Fakes = tuple[FakeEmbedder, FakeChatModel, FakeModerator]

CHAPTER_1 = b"# Chapter 1: Cells\n\nMitochondria are the powerhouse of the cell.\n"
CHAPTER_3 = b"# Chapter 3: Tides\n\nThe moon's gravity causes ocean tides twice a day.\n"


def docx(title: str, body: str) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = (
        f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>'
        f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>{title}</w:t></w:r></w:p>'
        f"<w:p><w:r><w:t>{body}</w:t></w:r></w:p></w:body></w:document>"
    )
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


CHAPTER_2 = docx("Chapter 2: Photosynthesis", "Chlorophyll turns sunlight into sugar.")


async def upload(
    client: httpx.AsyncClient,
    who: dict[str, str],
    class_id: uuid.UUID,
    files: list[tuple[str, bytes]],
    name: str = "Science term 1",
) -> httpx.Response:
    return await client.post(
        f"/api/v1/classes/{class_id}/batches",
        data={"name": name},
        files=[("files", (n, body)) for n, body in files],
        headers=auth(who),
    )


async def test_batch_upload_and_tracking(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-13, AC-14, AC-17: per-file results; batch list and detail with statuses."""
    grade9 = support.DEFAULT[0].classes[GRADE_9]
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    response = await upload(
        client,
        teacher,
        grade9,
        [
            ("ch1.md", CHAPTER_1),
            ("ch2.docx", CHAPTER_2),
            ("virus.exe", b"MZ.."),
            ("ch1-copy.md", CHAPTER_1),
        ],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    results = {f["filename"]: f for f in body["files"]}
    assert results["ch1.md"]["document"]["status"] == "pending"
    assert results["ch2.docx"]["document"]["class_id"] == str(grade9)
    assert "Unsupported file type" in results["virus.exe"]["error"]
    assert "Same file as" in results["ch1-copy.md"]["error"]
    batch_id = body["batch"]["id"]

    # Processing ran in the background (finished when the ASGI call returned).
    detail = (await client.get(f"/api/v1/batches/{batch_id}", headers=auth(teacher))).json()
    assert [d["filename"] for d in detail["documents"]] == ["ch1.md", "ch2.docx"]  # upload order
    assert {d["status"] for d in detail["documents"]} == {"indexed"}
    assert detail["documents"][1]["title"] == "Chapter 2: Photosynthesis"
    assert detail["counts"]["indexed"] == 2
    assert detail["total"] == 2
    assert detail["uploader_email"] == teacher["email"]

    listed = (await client.get(f"/api/v1/classes/{grade9}/batches", headers=auth(teacher))).json()
    assert listed["items"][0]["id"] == batch_id
    assert listed["items"][0]["counts"]["indexed"] == 2

    # The same file again in this class is a duplicate; in another class it is allowed.
    again = await upload(client, teacher, grade9, [("ch1.md", CHAPTER_1)], name="Again")
    assert "Already in this class" in again.json()["files"][0]["error"]


async def test_class_scope_in_both_branches(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-15: an approved student of the class finds its materials through BM25 and vector
    search; a student of another class, or a pending one, does not."""
    embedder, chat_model, _ = fakes
    school = support.DEFAULT[0]
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    up = await upload(client, teacher, school.classes[GRADE_9], [("tides.md", CHAPTER_3)])
    doc_id = up.json()["files"][0]["document"]["id"]

    mine = await support.signup(client, emails, prefix="s")
    other = await support.signup(client, emails, prefix="s", grades=(GRADE_10,))
    waiting = await support.signup(client, emails, prefix="s", approve=False)

    async with SessionFactory() as session, session.begin():
        users = {
            u.email: u
            for u in (
                await session.execute(
                    select(User).where(
                        User.email.in_([mine["email"], other["email"], waiting["email"]])
                    )
                )
            ).scalars()
        }
        stored = (
            await session.execute(
                select(Chunk.embedding).where(Chunk.document_id == uuid.UUID(doc_id)).limit(1)
            )
        ).scalar_one()
        search = SearchRepository(session)
        for email, expected in (
            (mine["email"], True),
            (other["email"], False),
            (waiting["email"], False),
        ):
            scope = await search_scope(session, users[email])
            bm25 = await search.bm25(scope, "tides moon", 10)
            vector = await search.vector(scope, list(stored), 10, embedder.model)
            assert (doc_id in {str(h.document_id) for h in bm25}) is expected, email
            assert (doc_id in {str(h.document_id) for h in vector}) is expected, email

        # Rule 4: the scope filter runs inside the BM25 scan.
        plan = await session.execute(
            text(
                "EXPLAIN (FORMAT JSON) SELECT c.id FROM chunks c "
                "WHERE c.content ||| 'tides' AND (c.owner_id = :o OR c.class_id = ANY(CAST(:c AS uuid[]))) "
                "ORDER BY pdb.score(c.id) DESC LIMIT 5"
            ),
            {"o": users[mine["email"]].id, "c": [school.classes[GRADE_9]]},
        )
        plan_text = json.dumps(plan.scalar_one())
        # Owner and classes are terms of the Tantivy query, not a filter after the top-k cut.
        assert "ParadeDB" in plan_text
        assert '\\"term_set\\"' in plan_text
        assert '\\"class_id\\"' in plan_text

    # Through chat: the student has no uploads of their own, and is answered from the class.
    chat = (await client.post("/api/v1/chat/sessions", json={}, headers=auth(mine))).json()
    answer = await client.post(
        f"/api/v1/chat/sessions/{chat['id']}/messages",
        json={"content": "What causes tides?"},
        headers=auth(mine),
    )
    assert "event: sources" in answer.text
    assert "tides.md" in answer.text
    assert chat_model.requests  # the model was asked, with the class passage


async def test_student_reads_class_documents(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-18: members list and open ready materials; others get 404."""
    school = support.DEFAULT[0]
    grade9 = school.classes[GRADE_9]
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    up = await upload(client, teacher, grade9, [("cells.md", CHAPTER_1 + b"\nextra")])
    doc_id = up.json()["files"][0]["document"]["id"]
    student = await support.signup(client, emails, prefix="s")
    outsider = await support.signup(client, emails, prefix="s", grades=(GRADE_10,))

    page = (await client.get(f"/api/v1/classes/{grade9}/documents", headers=auth(student))).json()
    assert doc_id in [d["id"] for d in page["items"]]
    opened = await client.get(f"/api/v1/documents/{doc_id}/file", headers=auth(student))
    assert opened.status_code == 200
    assert b"Mitochondria" in opened.content
    assert (
        await client.get(f"/api/v1/classes/{grade9}/documents", headers=auth(outsider))
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/documents/{doc_id}", headers=auth(outsider))
    ).status_code == 404
    # Class materials are not in the student's personal library list.
    personal = (await client.get("/api/v1/documents", headers=auth(student))).json()
    assert doc_id not in [d["id"] for d in personal["items"]]


async def test_searchable_counts_match_chat_scope(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-15: the count shown in chat is own uploads plus class materials, ready files only."""
    grade9 = support.DEFAULT[0].classes[GRADE_9]

    async def counts(who: dict[str, str]) -> dict[str, int]:
        response = await client.get("/api/v1/documents/searchable", headers=auth(who))
        assert response.status_code == 200, response.text
        body: dict[str, int] = response.json()
        assert body["total"] == body["own"] + body["class_materials"]
        return body

    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    student = await support.signup(client, emails, prefix="s")
    outsider = await support.signup(client, emails, prefix="s", grades=(GRADE_10,))
    waiting = await support.signup(client, emails, prefix="s", approve=False)
    # Other tests share this class, so compare with what was there before.
    before, outside = await counts(student), await counts(outsider)
    assert before["own"] == 0

    up = await upload(
        client,
        teacher,
        grade9,
        [("count-a.md", CHAPTER_1 + b"\ncount a"), ("count-b.md", CHAPTER_3 + b"\ncount b")],
    )
    held_id = uuid.UUID(up.json()["files"][1]["document"]["id"])
    after = await counts(student)
    assert after["class_materials"] == before["class_materials"] + 2
    # The teacher uploaded them, but they are class materials, counted once.
    assert await counts(teacher) == after
    assert await counts(outsider) == outside

    # A file held for verification is not searched, so nobody counts it, its uploader included.
    async with SessionFactory() as session, session.begin():
        held = await session.get(Document, held_id)
        assert held is not None
        held.status = DocumentStatus.pending_verification.value
    assert (await counts(student))["class_materials"] == before["class_materials"] + 1
    assert (await counts(teacher))["class_materials"] == before["class_materials"] + 1

    await client.post(
        "/api/v1/documents",
        files={"file": ("mine.md", b"# Mine\n\nMy own notes.\n")},
        headers=auth(teacher),
    )
    assert (await counts(teacher))["own"] == 1
    assert (await counts(student))["own"] == 0  # a private upload is the teacher's alone
    assert (
        await client.get("/api/v1/documents/searchable", headers=auth(waiting))
    ).status_code == 403


async def test_students_cannot_upload(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-28: no upload or replace for students; a file from before the change stays theirs."""
    student = await support.signup(client, emails, prefix="s")
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    note = {"file": ("note.md", b"# Note\n\nOld personal note.\n")}
    refused = await client.post("/api/v1/documents", files=note, headers=auth(student))
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Only teachers can do this."

    allowed = await client.post("/api/v1/documents", files=note, headers=auth(teacher))
    assert allowed.status_code == 202
    doc_id = allowed.json()["id"]
    # Make it the student's, as if uploaded before students lost uploading.
    async with SessionFactory() as session, session.begin():
        old = await session.get(Document, uuid.UUID(doc_id))
        assert old is not None
        old.owner_id = uuid.UUID(student["id"])
    path = f"/api/v1/documents/{doc_id}"
    assert (await client.get(f"{path}/file", headers=auth(student))).status_code == 200
    replaced = await client.put(f"{path}/file", files=note, headers=auth(student))
    assert replaced.status_code == 403
    assert (await client.delete(path, headers=auth(student))).status_code == 204


async def test_permissions(client: httpx.AsyncClient, emails: list[str], fakes: Fakes) -> None:
    """AC-16 and AC-26."""
    school = support.DEFAULT[0]
    grade9 = school.classes[GRADE_9]
    teacher9 = await support.signup(client, emails, prefix="t", role="teacher")
    teacher10 = await support.signup(client, emails, prefix="t", role="teacher", grades=(GRADE_10,))
    student = await support.signup(client, emails, prefix="s")

    assert (await upload(client, student, grade9, [("a.md", CHAPTER_1)])).status_code == 403
    assert (await upload(client, teacher10, grade9, [("a.md", CHAPTER_1)])).status_code == 404
    pending_teacher = await support.signup(
        client, emails, prefix="t", approve=False, role="teacher"
    )
    assert (await upload(client, pending_teacher, grade9, [("a.md", CHAPTER_1)])).status_code == 403

    up = await upload(client, teacher9, grade9, [("w.md", CHAPTER_3 + b"\nweather")])
    doc_id = up.json()["files"][0]["document"]["id"]
    batch_id = up.json()["batch"]["id"]
    assert (
        await client.get(f"/api/v1/batches/{batch_id}", headers=auth(teacher10))
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/documents/{doc_id}", headers=auth(student))
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/documents/{doc_id}", headers=auth(teacher10))
    ).status_code == 404

    # A second teacher of the same class may remove it.
    co_teacher = await support.signup(client, emails, prefix="t", role="teacher")
    assert (
        await client.delete(f"/api/v1/documents/{doc_id}", headers=auth(co_teacher))
    ).status_code == 204

    too_many = await upload(client, teacher9, grade9, [(f"f{i}.txt", b"x") for i in range(51)])
    assert too_many.status_code == 422
