"""Spec 016: content review before indexing, admin decisions and the resources page
(AC-19 to AC-25; ADR 0021)."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from app.db.models import Chunk, Document, LlmUsage
from app.db.session import SessionFactory
from app.llm.chat import FakeChatModel
from app.llm.embeddings import FakeEmbedder
from app.llm.moderation import FAKE_FAIL_MARKER, FAKE_FLAG_MARKER, FakeModerator
from tests.integration import support
from tests.integration.fixtures16 import RecordingNotifier
from tests.integration.support import GRADE_9, GRADE_10, auth

Fakes = tuple[FakeEmbedder, FakeChatModel, FakeModerator]

CLEAN = b"# Volcanoes\n\nMagma rises through the crust and erupts as lava.\n"
FLAGGED = b"# Notes\n\nSome text. " + FAKE_FLAG_MARKER.encode() + b" more text.\n"
DOWN = b"# Notes\n\n" + FAKE_FAIL_MARKER.encode() + b"\n"


@pytest.fixture
async def boss(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    user = await support.signup(client, emails, prefix="admin", role="teacher")
    await support.make_admin(user["email"])
    return user


async def personal_upload(
    client: httpx.AsyncClient, who: dict[str, str], name: str, body: bytes
) -> dict[str, object]:
    response = await client.post(
        "/api/v1/documents", files={"file": (name, body)}, headers=auth(who)
    )
    assert response.status_code == 202, response.text
    doc = (await client.get(f"/api/v1/documents/{response.json()['id']}", headers=auth(who))).json()
    return dict(doc)


async def chunk_count(document_id: object) -> int:
    async with SessionFactory() as session:
        result = await session.execute(
            select(func.count())
            .select_from(Chunk)
            .where(Chunk.document_id == uuid.UUID(str(document_id)))
        )
        return int(result.scalar_one())


async def test_clean_upload_is_indexed_and_review_usage_recorded(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-19: checked before embedding; clean files carry on as before."""
    _, _, moderator = fakes
    uploader = await support.signup(client, emails, prefix="u", role="teacher")
    doc = await personal_upload(client, uploader, "volcano.md", CLEAN)
    assert doc["status"] == "indexed"
    assert doc["review"] is None
    assert len(moderator.calls) == 1
    assert "Magma" in moderator.calls[0]
    async with SessionFactory() as session:
        kinds = (
            (
                await session.execute(
                    select(LlmUsage.kind).where(LlmUsage.document_id == uuid.UUID(str(doc["id"])))
                )
            )
            .scalars()
            .all()
        )
        assert "moderation" in kinds
        assert "embed_document" in kinds
        stored = await session.get(Document, uuid.UUID(str(doc["id"])))
        assert stored is not None
        assert stored.review is not None
        assert stored.review["flagged"] is False


async def test_flagged_held_without_chunks(
    client: httpx.AsyncClient,
    emails: list[str],
    fakes: Fakes,
    notifier: RecordingNotifier,
    boss: dict[str, str],
) -> None:
    """AC-20, AC-21: held as pending_verification, no chunks, admins told; not searchable."""
    embedder, _, _ = fakes
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    grade9 = support.DEFAULT[0].classes[GRADE_9]
    up = await client.post(
        f"/api/v1/classes/{grade9}/batches",
        data={"name": "Mixed"},
        files=[("files", ("bad.md", FLAGGED))],
        headers=auth(teacher),
    )
    doc_id = up.json()["files"][0]["document"]["id"]
    detail = (
        await client.get(f"/api/v1/batches/{up.json()['batch']['id']}", headers=auth(teacher))
    ).json()
    doc = detail["documents"][0]
    assert doc["status"] == "pending_verification"
    assert doc["review"]["categories"] == ["violence"]
    assert doc["review"]["reason"]
    assert detail["counts"]["pending_verification"] == 1
    assert await chunk_count(doc_id) == 0
    assert not embedder.calls  # nothing was embedded

    flagged = notifier.to(boss["id"], "review.flagged")
    assert flagged
    assert flagged[-1]["document_id"] == doc_id
    assert flagged[-1]["uploader"] == teacher["email"]
    assert flagged[-1]["school"] == support.DEFAULT[0].name
    assert flagged[-1]["class"] == "Grade 9"
    owner_events = notifier.to(teacher["id"], "document.status")
    assert owner_events[-1]["status"] == "pending_verification"

    # A student of the class neither lists nor opens it.
    student = await support.signup(client, emails, prefix="s")
    page = (await client.get(f"/api/v1/classes/{grade9}/documents", headers=auth(student))).json()
    assert doc_id not in [d["id"] for d in page["items"]]
    assert (
        await client.get(f"/api/v1/documents/{doc_id}/file", headers=auth(student))
    ).status_code == 404


async def test_reviewer_down_fails_closed(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes
) -> None:
    """AC-22."""
    uploader = await support.signup(client, emails, prefix="u", role="teacher")
    doc = await personal_upload(client, uploader, "outage.md", DOWN)
    assert doc["status"] == "pending_verification"
    assert doc["review"]["reason"] == "Automatic check unavailable"  # type: ignore[index]  # JSON
    assert await chunk_count(doc["id"]) == 0


async def test_admin_approve_indexes(
    client: httpx.AsyncClient,
    emails: list[str],
    fakes: Fakes,
    notifier: RecordingNotifier,
    boss: dict[str, str],
) -> None:
    """AC-23: approval indexes it without a second review and notifies the uploader."""
    _, _, moderator = fakes
    uploader = await support.signup(client, emails, prefix="u", role="teacher")
    doc = await personal_upload(client, uploader, "held.md", FLAGGED)
    calls_before = len(moderator.calls)

    decided = await client.post(
        f"/api/v1/admin/resources/{doc['id']}/decision",
        json={"decision": "approve", "note": "Fiction excerpt, fine"},
        headers=auth(boss),
    )
    assert decided.status_code == 200, decided.text
    after = (await client.get(f"/api/v1/documents/{doc['id']}", headers=auth(uploader))).json()
    assert after["status"] == "indexed"
    assert after["review"]["decision"] == "approved"
    assert after["review"]["note"] == "Fiction excerpt, fine"
    assert await chunk_count(doc["id"]) > 0
    assert len(moderator.calls) == calls_before  # not reviewed again
    statuses = [e["status"] for e in notifier.to(uploader["id"], "document.status")]
    assert "pending" in statuses
    assert statuses[-1] == "indexed"

    again = await client.post(
        f"/api/v1/admin/resources/{doc['id']}/decision",
        json={"decision": "reject"},
        headers=auth(boss),
    )
    assert again.status_code == 409  # only held files can be decided


async def test_admin_reject(
    client: httpx.AsyncClient,
    emails: list[str],
    fakes: Fakes,
    notifier: RecordingNotifier,
    boss: dict[str, str],
) -> None:
    uploader = await support.signup(client, emails, prefix="u", role="teacher")
    doc = await personal_upload(client, uploader, "nope.md", FLAGGED)
    decided = await client.post(
        f"/api/v1/admin/resources/{doc['id']}/decision",
        json={"decision": "reject", "note": "Graphic content"},
        headers=auth(boss),
    )
    assert decided.json()["status"] == "rejected"
    assert decided.json()["reviewed_at"] is not None
    assert await chunk_count(doc["id"]) == 0
    event = notifier.to(uploader["id"], "document.status")[-1]
    assert (event["status"], event["error"]) == ("rejected", "Graphic content")
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    forbidden = await client.post(
        f"/api/v1/admin/resources/{doc['id']}/decision",
        json={"decision": "approve"},
        headers=auth(teacher),
    )
    assert forbidden.status_code == 403


async def test_resources_filters_and_pages(
    client: httpx.AsyncClient, emails: list[str], fakes: Fakes, boss: dict[str, str]
) -> None:
    """AC-24 and AC-25."""
    school = support.DEFAULT[0]
    uploader = await support.signup(
        client, emails, prefix="res", role="teacher", grades=(GRADE_10,)
    )
    grade10 = school.classes[GRADE_10]
    files = [(f"res-{i}.md", CLEAN + f"\nVersion {i}".encode()) for i in range(3)]
    files.append(("res-bad.md", FLAGGED + b"\nres"))
    up = await client.post(
        f"/api/v1/classes/{grade10}/batches",
        data={"name": "Resource paging"},
        files=[("files", f) for f in files],
        headers=auth(uploader),
    )
    assert up.status_code == 201
    ids = [f["document"]["id"] for f in up.json()["files"]]

    base = {"uploader": uploader["email"]}
    everything = (
        await client.get("/api/v1/admin/resources", params=base, headers=auth(boss))
    ).json()
    assert everything["total"] == 4
    row = next(r for r in everything["items"] if r["filename"] == "res-bad.md")
    assert row["status"] == "pending_verification"
    assert (row["school_name"], row["class_name"], row["batch_name"]) == (
        school.name,
        "Grade 10",
        "Resource paging",
    )
    assert row["uploader_role"] == "teacher"
    assert row["review"]["categories"] == ["violence"]

    held = (
        await client.get(
            "/api/v1/admin/resources",
            params={**base, "status": "pending_verification"},
            headers=auth(boss),
        )
    ).json()
    assert [r["filename"] for r in held["items"]] == ["res-bad.md"]
    ok = (
        await client.get(
            "/api/v1/admin/resources", params={**base, "status": "successful"}, headers=auth(boss)
        )
    ).json()
    assert ok["total"] == 3

    by_place = (
        await client.get(
            "/api/v1/admin/resources",
            params={**base, "school_id": str(school.id), "class_id": str(grade10), "q": "RES-1"},
            headers=auth(boss),
        )
    ).json()
    assert [r["filename"] for r in by_place["items"]] == ["res-1.md"]

    # Dates: move one file back a week, then filter by upload date.
    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(Document)
            .where(Document.id == uuid.UUID(ids[0]))
            .values(created_at=datetime.now(UTC) - timedelta(days=7))
        )
    today = datetime.now(UTC).date()
    recent = (
        await client.get(
            "/api/v1/admin/resources",
            params={**base, "date_from": str(today - timedelta(days=1))},
            headers=auth(boss),
        )
    ).json()
    assert ids[0] not in [r["id"] for r in recent["items"]]
    assert recent["total"] == 3
    old = (
        await client.get(
            "/api/v1/admin/resources",
            params={**base, "date_to": str(today - timedelta(days=6))},
            headers=auth(boss),
        )
    ).json()
    assert [r["id"] for r in old["items"]] == [ids[0]]
    backwards = await client.get(
        "/api/v1/admin/resources",
        params={"date_from": str(today), "date_to": str(today - timedelta(days=2))},
        headers=auth(boss),
    )
    assert backwards.status_code == 422

    # Pages of 1: newest first, no repeats, every row once.
    seen: list[str] = []
    cursor = None
    while True:
        params: dict[str, str | int] = {**base, "limit": 1}
        if cursor:
            params["cursor"] = cursor
        page = (
            await client.get("/api/v1/admin/resources", params=params, headers=auth(boss))
        ).json()
        seen += [r["id"] for r in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert sorted(seen) == sorted(ids)
    assert len(seen) == 4

    summary = (
        await client.get("/api/v1/admin/resources/summary", params=base, headers=auth(boss))
    ).json()
    assert summary["counts"]["successful"] == 3
    assert summary["counts"]["pending_verification"] == 1
    assert summary["counts"]["rejected"] == 0

    # AC-25: the admin opens the held file.
    held_id = held["items"][0]["id"]
    opened = await client.get(f"/api/v1/admin/resources/{held_id}/file", headers=auth(boss))
    assert opened.status_code == 200
    assert FAKE_FLAG_MARKER.encode() in opened.content
    student = await support.signup(client, emails, prefix="s")
    assert (await client.get("/api/v1/admin/resources", headers=auth(student))).status_code == 403
