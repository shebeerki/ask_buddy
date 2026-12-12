"""Spec 016: grade levels, schools and their classes (AC-8 to AC-11)."""

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import delete, select

from app.db.models import School, SchoolClass
from app.db.session import SessionFactory
from tests.integration import support
from tests.integration.support import auth


@pytest.fixture
async def boss(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    user = await support.signup(client, emails, prefix="admin", role="teacher")
    await support.make_admin(user["email"])
    return user


@pytest.fixture
async def made_schools() -> AsyncIterator[list[str]]:
    ids: list[str] = []
    yield ids
    async with SessionFactory() as session, session.begin():
        school_ids = [uuid.UUID(i) for i in ids]
        await session.execute(delete(SchoolClass).where(SchoolClass.school_id.in_(school_ids)))
        await session.execute(delete(School).where(School.id.in_(school_ids)))


async def test_grade_levels_in_order(client: httpx.AsyncClient) -> None:
    """AC-8."""
    levels = (await client.get("/api/v1/grade-levels")).json()
    assert [g["name"] for g in levels][:4] == ["Pre-KG", "KG 1", "KG 2", "Grade 1"]
    assert levels[-1]["name"] == "Grade 13"
    assert len(levels) == 16


async def test_create_edit_and_list_schools(
    client: httpx.AsyncClient, boss: dict[str, str], made_schools: list[str]
) -> None:
    """AC-9 and AC-11."""
    name = f"Al Noor {uuid.uuid4().hex[:6]}"
    created = await client.post(
        "/api/v1/admin/schools",
        json={
            "name": name,
            "emirate": "Sharjah",
            "curriculum": "British",
            "grade_level_ids": [1, 4, 16],
        },
        headers=auth(boss),
    )
    assert created.status_code == 201, created.text
    school = created.json()
    made_schools.append(school["id"])
    assert [c["grade_name"] for c in school["classes"]] == ["Pre-KG", "Grade 1", "Grade 13"]

    dup = await client.post(
        "/api/v1/admin/schools",
        json={"name": name.upper(), "emirate": "Sharjah", "grade_level_ids": [4]},
        headers=auth(boss),
    )
    assert dup.status_code == 409  # unique per emirate, ignoring case
    elsewhere = await client.post(
        "/api/v1/admin/schools",
        json={"name": name, "emirate": "Ajman", "grade_level_ids": [4]},
        headers=auth(boss),
    )
    assert elsewhere.status_code == 201  # same name in another emirate is fine
    made_schools.append(elsewhere.json()["id"])
    unknown = await client.post(
        "/api/v1/admin/schools",
        json={"name": f"X {uuid.uuid4().hex[:6]}", "emirate": "Dubai", "grade_level_ids": [99]},
        headers=auth(boss),
    )
    assert unknown.status_code == 422

    edited = await client.patch(
        f"/api/v1/admin/schools/{school['id']}",
        json={"grade_level_ids": [4, 5], "curriculum": None},
        headers=auth(boss),
    )
    assert edited.status_code == 200, edited.text
    assert [c["grade_name"] for c in edited.json()["classes"]] == ["Grade 1", "Grade 2"]
    assert edited.json()["curriculum"] is None

    # Public lists for the sign-up drop-downs (no sign-in).
    found = (await client.get("/api/v1/schools", params={"q": name[:9]})).json()
    assert school["id"] in [s["id"] for s in found["items"]]
    classes = (await client.get(f"/api/v1/schools/{school['id']}/classes")).json()
    assert [c["grade_name"] for c in classes] == ["Grade 1", "Grade 2"]


async def test_schools_page_by_cursor(
    client: httpx.AsyncClient, boss: dict[str, str], made_schools: list[str]
) -> None:
    tag = uuid.uuid4().hex[:6]
    for i in range(5):
        r = await client.post(
            "/api/v1/admin/schools",
            json={"name": f"Paging {tag} {i}", "emirate": "Dubai", "grade_level_ids": [4]},
            headers=auth(boss),
        )
        made_schools.append(r.json()["id"])
    names: list[str] = []
    cursor = None
    while True:
        params: dict[str, str | int] = {"q": f"Paging {tag}", "limit": 2}
        if cursor:
            params["cursor"] = cursor
        body = (await client.get("/api/v1/schools", params=params)).json()
        assert body["total"] == 5
        names += [s["name"] for s in body["items"]]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert names == [f"Paging {tag} {i}" for i in range(5)]


async def test_grade_in_use_cannot_be_removed(
    client: httpx.AsyncClient, emails: list[str], boss: dict[str, str]
) -> None:
    """AC-10: 409 with the counts while a class has students."""
    school = support.DEFAULT[0]
    await support.signup(client, emails, prefix="s")  # a Grade 9 student
    keep = [g for g in school.classes if g != support.GRADE_9]
    refused = await client.patch(
        f"/api/v1/admin/schools/{school.id}", json={"grade_level_ids": keep}, headers=auth(boss)
    )
    assert refused.status_code == 409
    assert "Grade 9 has" in refused.json()["detail"]
    async with SessionFactory() as session:
        still = await session.execute(
            select(SchoolClass).where(SchoolClass.id == school.classes[support.GRADE_9])
        )
        assert still.first() is not None


async def test_only_admins_manage_schools(client: httpx.AsyncClient, emails: list[str]) -> None:
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    response = await client.post(
        "/api/v1/admin/schools",
        json={"name": "Nope School", "emirate": "Dubai", "grade_level_ids": [4]},
        headers=auth(teacher),
    )
    assert response.status_code == 403
