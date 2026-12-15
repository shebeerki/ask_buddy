"""Users, looked up by id, email or Google account; approval queues (spec 016)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserRole, UserStatus
from app.db.repositories.pagination import after_key
from app.db.repositories.schools import _escape_like


@dataclass(frozen=True)
class UserFilters:
    role: str | None = None
    status: str | None = None
    school_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None
    q: str | None = None  # email or name contains


class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, user_id: uuid.UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email.lower()))
        return result.scalar_one_or_none()

    async def get_by_google_sub(self, sub: str) -> User | None:
        result = await self.session.execute(select(User).where(User.google_sub == sub))
        return result.scalar_one_or_none()

    async def create(self, user: User) -> User:
        user.email = user.email.lower()
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def admin_ids(self) -> list[uuid.UUID]:
        rows = await self.session.execute(
            select(User.id).where(
                User.role == UserRole.admin.value,
                User.status == UserStatus.approved.value,
                User.is_active,
            )
        )
        return list(rows.scalars().all())

    async def pending_members(self, role: str | None = None) -> list[User]:
        """Teachers and students waiting for approval, oldest first."""
        roles = [role] if role else [UserRole.teacher.value, UserRole.student.value]
        rows = await self.session.execute(
            select(User)
            .where(User.status == UserStatus.pending.value, User.role.in_(roles))
            .order_by(User.created_at, User.id)
        )
        return list(rows.scalars().all())

    def _where(self, f: UserFilters) -> list[ColumnElement[bool]]:
        where: list[ColumnElement[bool]] = []
        if f.role:
            where.append(User.role == f.role)
        if f.status:
            where.append(User.status == f.status)
        if f.school_id:
            where.append(User.school_id == f.school_id)
        if f.class_id:
            where.append(User.class_id == f.class_id)
        if f.q and f.q.strip():
            pattern = f"%{_escape_like(f.q.strip().lower())}%"
            where.append(
                or_(
                    User.email.like(pattern, escape="\\"),
                    func.lower(User.full_name).like(pattern, escape="\\"),
                )
            )
        return where

    async def list_page(
        self, f: UserFilters, after: tuple[object, ...] | None, limit: int
    ) -> tuple[list[User], int]:
        """Newest first."""
        where = self._where(f)
        stmt = select(User).where(*where)
        if (cond := after_key([User.created_at, User.id], after)) is not None:
            stmt = stmt.where(cond)
        rows = await self.session.execute(
            stmt.order_by(User.created_at.desc(), User.id.desc()).limit(limit)
        )
        total = await self.session.execute(select(func.count()).select_from(User).where(*where))
        return list(rows.scalars().all()), int(total.scalar_one())
