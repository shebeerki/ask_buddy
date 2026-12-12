"""Create and edit schools and the grades they run (spec 016 AC-9, AC-10)."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.schools import SchoolIn, SchoolUpdate
from app.db.models import School, User
from app.db.repositories.schools import SchoolRepository


class SchoolError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class SchoolService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repo = SchoolRepository(session)

    async def _check_grades(self, grade_level_ids: list[int]) -> set[int]:
        wanted = set(grade_level_ids)
        if not wanted <= await self.repo.grade_level_ids():
            raise SchoolError(422, "Unknown grade level.")
        return wanted

    async def create(self, admin: User, body: SchoolIn) -> School:
        grades = await self._check_grades(body.grade_level_ids)
        if await self.repo.name_taken(body.name, body.emirate):
            raise SchoolError(
                409, f"A school named “{body.name}” already exists in {body.emirate}."
            )
        school = School(
            name=body.name, emirate=body.emirate, curriculum=body.curriculum, created_by=admin.id
        )
        self.session.add(school)
        await self.session.flush()
        for grade in sorted(grades):
            await self.repo.add_class(school.id, grade)
        await self.session.commit()
        return await self._reload(school.id)

    async def update(self, school_id: uuid.UUID, body: SchoolUpdate) -> School:
        school = await self.repo.get_school(school_id)
        if school is None:
            raise SchoolError(404, "School not found.")
        name = body.name if body.name is not None else school.name
        emirate = body.emirate if body.emirate is not None else school.emirate
        if (name, emirate) != (school.name, school.emirate) and await self.repo.name_taken(
            name, emirate, except_id=school.id
        ):
            raise SchoolError(409, f"A school named “{name}” already exists in {emirate}.")
        school.name, school.emirate = name, emirate
        if "curriculum" in body.model_fields_set:
            school.curriculum = body.curriculum
        if body.grade_level_ids is not None:
            wanted = await self._check_grades(body.grade_level_ids)
            current = {c.grade_level_id: c for c in school.classes}
            removed = [c for grade, c in current.items() if grade not in wanted]
            # AC-10: a class with students or materials can't be taken away.
            blocked: list[str] = []
            for school_class in removed:
                usage = await self.repo.class_usage(school_class.id)
                if usage.students or usage.documents:
                    blocked.append(
                        f"{school_class.grade_level.name} has {usage.students} student(s) and "
                        f"{usage.documents} material(s)"
                    )
            if blocked:
                raise SchoolError(409, "Can't remove: " + "; ".join(blocked) + ".")
            for school_class in removed:
                await self.repo.remove_class(school_class.id)
            for grade in sorted(wanted - current.keys()):
                await self.repo.add_class(school.id, grade)
        await self.session.commit()
        return await self._reload(school.id)

    async def _reload(self, school_id: uuid.UUID) -> School:
        self.session.expire_all()
        school = await self.repo.get_school(school_id)
        assert school is not None  # noqa: S101  # just written in this session
        return school
