"""Schools and their classes: public lists for the sign-up drop-downs, admin create and edit
(spec 016 AC-8 to AC-11)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.pagination import Page, encode_cursor, list_name, read_cursor
from app.api.schemas.schools import (
    ClassOut,
    GradeLevelOut,
    SchoolIn,
    SchoolOut,
    SchoolUpdate,
)
from app.db.models import School
from app.db.repositories.schools import SchoolRepository
from app.dependencies import AdminUser, SessionDep
from app.schools.service import SchoolError, SchoolService

router = APIRouter(tags=["schools"])

# Public lists have no user: their cursors are issued to the nil UUID.
PUBLIC = uuid.UUID(int=0)


def school_out(school: School) -> SchoolOut:
    return SchoolOut(
        id=school.id,
        name=school.name,
        emirate=school.emirate,
        curriculum=school.curriculum,
        created_at=school.created_at,
        classes=[
            ClassOut.of(c, school.name)
            for c in sorted(school.classes, key=lambda c: c.grade_level.sort_order)
        ],
    )


@router.get("/grade-levels")
async def grade_levels(session: SessionDep) -> list[GradeLevelOut]:
    return [GradeLevelOut.model_validate(g) for g in await SchoolRepository(session).grade_levels()]


@router.get("/schools")
async def list_schools(
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> Page[SchoolOut]:
    name = list_name("schools", {"q": q})
    after = read_cursor(cursor, PUBLIC, name)
    schools, total = await SchoolRepository(session).list_schools(q, after, limit + 1)
    more = len(schools) > limit
    schools = schools[:limit]
    next_cursor = encode_cursor(PUBLIC, name, (schools[-1].name, schools[-1].id)) if more else None
    return Page(items=[school_out(s) for s in schools], next_cursor=next_cursor, total=total)


@router.get("/schools/{school_id}/classes", responses={404: {}})
async def school_classes(school_id: uuid.UUID, session: SessionDep) -> list[ClassOut]:
    repo = SchoolRepository(session)
    school = await repo.get_school(school_id)
    if school is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "School not found.")
    return school_out(school).classes


@router.post("/admin/schools", status_code=status.HTTP_201_CREATED, responses={409: {}, 422: {}})
async def create_school(body: SchoolIn, admin: AdminUser, session: SessionDep) -> SchoolOut:
    try:
        return school_out(await SchoolService(session).create(admin, body))
    except SchoolError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, str(exc)) from None


@router.patch("/admin/schools/{school_id}", responses={404: {}, 409: {}, 422: {}})
async def update_school(
    school_id: uuid.UUID, body: SchoolUpdate, admin: AdminUser, session: SessionDep
) -> SchoolOut:
    try:
        return school_out(await SchoolService(session).update(school_id, body))
    except SchoolError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, str(exc)) from None
