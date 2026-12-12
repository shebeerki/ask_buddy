"""Accounts: role, school and class on sign-up, and the approval chain (spec 016, ADR 0019).

Teachers are approved by admins; students by an approved teacher of their class, or an admin.
Approvers hear about each new sign-up through their notification stream (ADR 0006).
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.schemas.admin import AdminUserOut
from app.api.schemas.auth import MeOut, ProfileIn
from app.api.schemas.schools import ClassOut, SchoolBrief
from app.db.models import School, SchoolClass, TeacherClass, User, UserRole, UserStatus
from app.db.repositories.schools import SchoolRepository
from app.db.repositories.users import UserRepository
from app.notifications.service import Notifier, account_pending_event, publish_many


class AccountError(Exception):
    """A request about an account that can't be done; `status_code` is the HTTP answer."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def class_label(school_class: SchoolClass, school_name: str | None = None) -> str:
    name = school_name or (school_class.school.name if "school" in school_class.__dict__ else None)
    grade = school_class.grade_level.name
    return f"{grade} · {name}" if name else grade


class AccountService:
    def __init__(self, session: AsyncSession, notifier: Notifier):
        self.session = session
        self.notifier = notifier
        self.users = UserRepository(session)
        self.schools = SchoolRepository(session)

    async def _check_profile(self, profile: ProfileIn) -> tuple[School, list[SchoolClass]]:
        school = await self.schools.get_school(profile.school_id)
        if school is None:
            raise AccountError(422, "Choose a school from the list.")
        classes = await self.schools.classes_by_ids(profile.class_ids)
        if len(classes) != len(profile.class_ids) or any(c.school_id != school.id for c in classes):
            raise AccountError(422, "Choose classes of the selected school.")
        return school, classes

    async def apply_profile(self, user: User, profile: ProfileIn) -> None:
        """Set role, school and class(es) on a new or incomplete account; it is then pending.
        Call before the commit; call `notify_approvers` after it."""
        school, classes = await self._check_profile(profile)
        user.role = profile.role
        user.status = UserStatus.pending.value
        user.school_id = school.id
        if profile.role == UserRole.student.value:
            user.class_id = classes[0].id
        else:
            user.class_id = None
            await self.session.flush()  # the user row must exist for the FK
            for c in classes:
                await self.schools.add_teacher(user.id, c.id, assigned_by=None)

    async def notify_approvers(self, user: User) -> None:
        """AC-5: admins for a teacher; the class's teachers (or admins) for a student."""
        label: str | None = None
        recipients: list[uuid.UUID] = []
        if user.role == UserRole.student.value and user.class_id is not None:
            school_class = await self.schools.get_class(user.class_id)
            if school_class is not None:
                label = class_label(school_class)
            recipients = await self.schools.approved_teacher_ids(user.class_id)
        if not recipients:
            recipients = await self.users.admin_ids()
        await publish_many(
            self.notifier,
            recipients,
            account_pending_event(
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=user.role,
                class_label=label,
            ),
        )

    async def decide(
        self, actor: User, target_id: uuid.UUID, approve: bool, note: str | None
    ) -> User:
        """Approve or reject a teacher or student. Admins decide anyone but admins; teachers
        decide only students of classes they teach (others are 404 to them, AC-4)."""
        target = await self.users.get(target_id)
        if target is None or target.role == UserRole.admin.value:
            raise AccountError(404, "User not found.")
        if actor.role != UserRole.admin.value:
            allowed = (
                target.role == UserRole.student.value
                and target.class_id is not None
                and await self.schools.teaches(actor.id, target.class_id)
            )
            if not allowed:
                raise AccountError(404, "User not found.")
        if target.status == UserStatus.incomplete.value:
            raise AccountError(409, "This account hasn't chosen its school and class yet.")
        target.status = (UserStatus.approved if approve else UserStatus.rejected).value
        target.reviewed_by = actor.id
        target.reviewed_at = datetime.now(UTC)
        target.review_note = note.strip() if note and note.strip() else None
        await self.session.flush()
        return target

    # --- views

    async def me(self, user: User) -> MeOut:
        out = MeOut.model_validate(user)
        if user.school_id is not None:
            school = await self.schools.get_school(user.school_id)
            if school is not None:
                out.school = SchoolBrief.model_validate(school)
        if user.class_id is not None:
            school_class = await self.schools.get_class(user.class_id)
            if school_class is not None:
                out.student_class = ClassOut.of(school_class, school_class.school.name)
        if user.role == UserRole.teacher.value:
            classes = await self.schools.classes_by_ids(
                await self.schools.teacher_class_ids(user.id)
            )
            out.teacher_classes = [ClassOut.of(c, c.school.name) for c in _sorted(classes)]
        return out

    async def admin_views(self, users: Sequence[User]) -> list[AdminUserOut]:
        """Users with their school and class names, loaded in a few queries."""
        ids = [u.id for u in users]
        school_ids = {u.school_id for u in users if u.school_id}
        schools = {
            s.id: s.name
            for s in (
                await self.session.execute(select(School).where(School.id.in_(school_ids)))
            ).scalars()
        }
        class_ids = {u.class_id for u in users if u.class_id}
        rows = await self.session.execute(
            select(TeacherClass.teacher_id, SchoolClass)
            .join(SchoolClass, SchoolClass.id == TeacherClass.class_id)
            .where(TeacherClass.teacher_id.in_(ids))
            .options(selectinload(SchoolClass.school))
        )
        teaching: dict[uuid.UUID, list[SchoolClass]] = {}
        for teacher_id, school_class in rows.all():
            teaching.setdefault(teacher_id, []).append(school_class)
        classes = {c.id: c for c in await self.schools.classes_by_ids(list(class_ids))}
        return [
            AdminUserOut(
                id=u.id,
                email=u.email,
                full_name=u.full_name,
                role=u.role,
                status=u.status,
                school_id=u.school_id,
                school_name=schools.get(u.school_id) if u.school_id else None,
                class_id=u.class_id,
                class_name=classes[u.class_id].grade_level.name if u.class_id in classes else None,
                teacher_classes=[class_label(c) for c in _sorted(teaching.get(u.id, []))],
                review_note=u.review_note,
                reviewed_at=u.reviewed_at,
                created_at=u.created_at,
            )
            for u in users
        ]


def _sorted(classes: Sequence[SchoolClass]) -> list[SchoolClass]:
    return sorted(classes, key=lambda c: (c.school.name, c.grade_level.sort_order))
