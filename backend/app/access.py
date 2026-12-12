"""Who may search, read and change what (spec 016, ADRs 0019 and 0020).

Permissions are data for SQL: `search_scope` turns a user into the owner id and class ids that
every search and document read filters on. Nothing here is decided by a prompt.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, User, UserRole, UserStatus
from app.db.repositories.schools import SchoolRepository
from app.db.repositories.search import SearchScope


async def class_ids_of(session: AsyncSession, user: User) -> tuple[uuid.UUID, ...]:
    """Classes whose materials the user studies: an approved student's class, a teacher's
    classes. Admins study only their own uploads (they review everything elsewhere)."""
    if user.status != UserStatus.approved.value:
        return ()
    if user.role == UserRole.student.value:
        return (user.class_id,) if user.class_id else ()
    if user.role == UserRole.teacher.value:
        return tuple(await SchoolRepository(session).teacher_class_ids(user.id))
    return ()


async def search_scope(session: AsyncSession, user: User) -> SearchScope:
    return SearchScope(owner_id=user.id, class_ids=await class_ids_of(session, user))


async def search_scope_for(session: AsyncSession, user_id: uuid.UUID) -> SearchScope:
    user = await session.get(User, user_id)
    if user is None:
        return SearchScope(owner_id=user_id)
    return await search_scope(session, user)


async def can_manage_class(session: AsyncSession, user: User, class_id: uuid.UUID) -> bool:
    """Upload to, track and approve students of a class: its teachers and admins."""
    if user.status != UserStatus.approved.value:
        return False
    if user.role == UserRole.admin.value:
        return True
    return user.role == UserRole.teacher.value and await SchoolRepository(session).teaches(
        user.id, class_id
    )


async def can_change_document(session: AsyncSession, user: User, document: Document) -> bool:
    """Replace or delete: the uploader, a teacher of the document's class, or an admin."""
    if document.owner_id == user.id or user.role == UserRole.admin.value:
        return True
    return document.class_id is not None and await can_manage_class(
        session, user, document.class_id
    )
