"""Shared helpers for integration tests since spec 016: every account belongs to a school and
needs approval before it can use the app."""

import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import delete, select, update

from app.db.models import (
    Document,
    School,
    SchoolClass,
    TeacherClass,
    UploadBatch,
    User,
    UserRole,
    UserStatus,
)
from app.db.session import SessionFactory

GRADE_9, GRADE_10, KG_1 = 12, 13, 2  # grade_levels ids (Grade n is n + 3)


@dataclass
class TestSchool:
    id: uuid.UUID
    name: str
    classes: dict[int, uuid.UUID] = field(default_factory=dict)  # grade level id -> class id


# Set by the session fixture in conftest.py; used by helpers in older test modules.
DEFAULT: list[TestSchool] = []


async def create_school(grades: tuple[int, ...] = (KG_1, GRADE_9, GRADE_10)) -> TestSchool:
    name = f"Test School {uuid.uuid4().hex[:8]}"
    async with SessionFactory() as session, session.begin():
        school = School(name=name, emirate="Dubai")
        session.add(school)
        await session.flush()
        result = TestSchool(school.id, name)
        for grade in grades:
            school_class = SchoolClass(school_id=school.id, grade_level_id=grade)
            session.add(school_class)
            await session.flush()
            result.classes[grade] = school_class.id
    return result


async def drop_school(school: TestSchool) -> None:
    """Remove everything that points at the school, then the school."""
    class_ids = list(school.classes.values())
    async with SessionFactory() as session, session.begin():
        users = select(User.id).where(User.school_id == school.id)
        await session.execute(delete(Document).where(Document.owner_id.in_(users)))
        await session.execute(delete(Document).where(Document.class_id.in_(class_ids)))
        await session.execute(delete(UploadBatch).where(UploadBatch.class_id.in_(class_ids)))
        await session.execute(delete(TeacherClass).where(TeacherClass.class_id.in_(class_ids)))
        await session.execute(delete(User).where(User.school_id == school.id))
        await session.execute(delete(SchoolClass).where(SchoolClass.school_id == school.id))
        await session.execute(delete(School).where(School.id == school.id))


def profile(
    school: TestSchool | None = None, role: str = "student", grades: tuple[int, ...] = (GRADE_9,)
) -> dict[str, Any]:
    school = school or DEFAULT[0]
    return {
        "role": role,
        "school_id": str(school.id),
        "class_ids": [str(school.classes[g]) for g in grades],
    }


async def set_status(email: str, status: UserStatus = UserStatus.approved) -> None:
    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(User).where(User.email == email.lower()).values(status=status.value)
        )


async def make_admin(email: str) -> None:
    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(User)
            .where(User.email == email.lower())
            .values(role=UserRole.admin.value, status=UserStatus.approved.value, class_id=None)
        )


async def signup(
    client: httpx.AsyncClient,
    emails: list[str],
    *,
    prefix: str = "user",
    approve: bool = True,
    **profile_args: Any,
) -> dict[str, str]:
    """Sign up (a Grade 9 student of the default school unless told otherwise); approve the
    account unless approve=False. Returns headers plus "email" and "id"."""
    email = f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"
    emails.append(email)
    response = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "s3cret-pass",
            "full_name": "T",
            **profile(**profile_args),
        },
    )
    assert response.status_code == 201, response.text
    if approve:
        await set_status(email)
    body = response.json()
    return {
        "Authorization": f"Bearer {body['access_token']}",
        "email": email,
        "id": body["user"]["id"],
    }


def auth(headers: dict[str, str]) -> dict[str, str]:
    return {"Authorization": headers["Authorization"]}
