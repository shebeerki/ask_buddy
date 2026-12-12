"""FastAPI dependencies: database session, the signed-in user and their role (ADR 0019)."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserRole, UserStatus
from app.db.session import SessionFactory
from app.security import InvalidTokenError, decode_access_token

_bearer = HTTPBearer(auto_error=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not signed in",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise unauthorized from None
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


# Signed in, whatever the approval status: only /auth/* uses this directly (spec 016 AC-2).
CurrentUser = Annotated[User, Depends(get_current_user)]

_NOT_APPROVED = {
    UserStatus.pending.value: "Your account is waiting for approval.",
    UserStatus.rejected.value: "Your account was not approved.",
    UserStatus.incomplete.value: "Finish setting up your account first.",
}


async def get_approved_user(user: CurrentUser) -> User:
    if user.status != UserStatus.approved.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _NOT_APPROVED.get(user.status, "Forbidden"))
    return user


ApprovedUser = Annotated[User, Depends(get_approved_user)]


async def get_teacher_user(user: ApprovedUser) -> User:
    """Teachers and admins (admins can do everything a teacher can, in any class)."""
    if user.role not in (UserRole.teacher.value, UserRole.admin.value):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only teachers can do this.")
    return user


TeacherUser = Annotated[User, Depends(get_teacher_user)]


async def get_admin_user(user: ApprovedUser) -> User:
    if user.role != UserRole.admin.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can do this.")
    return user


AdminUser = Annotated[User, Depends(get_admin_user)]
