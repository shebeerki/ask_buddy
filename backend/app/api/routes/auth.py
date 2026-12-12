"""Sign-up and sign-in with email and password, or with Google (OAuth 2.0 authorization code
flow, done on the server so the client secret never reaches the browser)."""

import logging
import secrets
from typing import Annotated
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError

from app.accounts.service import AccountError, AccountService
from app.api.schemas.auth import (
    LoginIn,
    MeOut,
    ProfileIn,
    ProvidersOut,
    SignupIn,
    TokenOut,
    UserOut,
)
from app.config import settings
from app.db.models import User, UserStatus
from app.db.repositories.users import UserRepository
from app.dependencies import CurrentUser, SessionDep
from app.notifications.service import get_notifier
from app.security import (
    InvalidTokenError,
    create_access_token,
    create_state_token,
    hash_password,
    read_state_token,
    verify_password,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105  # a URL, not a secret
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
STATE_COOKIE = "oauth_state"


def _token_response(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(user.id),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserOut.model_validate(user),
    )


@router.get("/providers")
async def providers() -> ProvidersOut:
    """Which sign-in methods the UI should offer."""
    return ProvidersOut(google=settings.google_enabled)


@router.post("/signup", status_code=status.HTTP_201_CREATED, responses={409: {}, 422: {}})
async def signup(body: SignupIn, session: SessionDep) -> TokenOut:
    """A teacher or student account, pending approval (spec 016 AC-1, AC-2)."""
    repo = UserRepository(session)
    if await repo.get_by_email(body.email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    accounts = AccountService(session, get_notifier())
    try:
        user = await repo.create(
            User(
                email=body.email,
                full_name=body.full_name,
                hashed_password=hash_password(body.password),
                role=body.role,
                status=UserStatus.incomplete.value,
            )
        )
        await accounts.apply_profile(user, body)
        await session.commit()
    except AccountError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, str(exc)) from None
    except IntegrityError:  # a concurrent sign-up with the same email
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists."
        ) from None
    await session.refresh(user)
    await accounts.notify_approvers(user)
    return _token_response(user)


@router.post("/complete-profile", responses={409: {}, 422: {}})
async def complete_profile(body: ProfileIn, user: CurrentUser, session: SessionDep) -> MeOut:
    """A Google sign-in chooses role, school and class; then it waits for approval (AC-7)."""
    if user.status != UserStatus.incomplete.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your profile is already set up.")
    accounts = AccountService(session, get_notifier())
    try:
        await accounts.apply_profile(user, body)
        await session.commit()
    except AccountError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, str(exc)) from None
    await session.refresh(user)
    await accounts.notify_approvers(user)
    return await accounts.me(user)


@router.post("/login")
async def login(body: LoginIn, session: SessionDep) -> TokenOut:
    user = await UserRepository(session).get_by_email(body.email)
    if not verify_password(body.password, user.hashed_password if user else None) or (
        user is None or not user.is_active
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password.")
    return _token_response(user)


@router.get("/me")
async def me(user: CurrentUser, session: SessionDep) -> MeOut:
    """Signed in, whatever the approval status: the UI shows the waiting page from this."""
    return await AccountService(session, get_notifier()).me(user)


@router.get("/google/login")
async def google_login() -> RedirectResponse:
    if not settings.google_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Google sign-in is not configured.")
    nonce = secrets.token_urlsafe(24)
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": nonce,
        "prompt": "select_account",
    }
    response = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}")
    # The state must come back unchanged in the callback, from the same browser (CSRF).
    response.set_cookie(
        STATE_COOKIE,
        create_state_token(nonce),
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.GOOGLE_REDIRECT_URI.startswith("https://"),
        path="/api/v1/auth/google",
    )
    return response


def _frontend_redirect(fragment: dict[str, str]) -> RedirectResponse:
    # The token goes in the URL fragment: browsers never send it to any server or log.
    response = RedirectResponse(f"{settings.FRONTEND_URL}/auth/callback#{urlencode(fragment)}")
    response.delete_cookie(STATE_COOKIE, path="/api/v1/auth/google")
    return response


@router.get("/google/callback")
async def google_callback(
    session: SessionDep,
    code: Annotated[str | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
    oauth_state: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    if error or not code or not state:
        return _frontend_redirect({"error": "Google sign-in was cancelled."})
    try:
        if oauth_state is None or read_state_token(oauth_state) != state:
            raise InvalidTokenError("state mismatch")
    except InvalidTokenError:
        return _frontend_redirect({"error": "Sign-in expired. Please try again."})

    try:
        profile = await _google_profile(code)
    except httpx.HTTPError:
        logger.exception("google token exchange failed")
        return _frontend_redirect({"error": "Couldn't sign in with Google. Please try again."})
    if not profile.get("email_verified") or not profile.get("email") or not profile.get("sub"):
        return _frontend_redirect({"error": "Your Google account has no verified email."})

    repo = UserRepository(session)
    user = await repo.get_by_google_sub(profile["sub"])
    if user is None:
        user = await repo.get_by_email(profile["email"])
        if user is not None:
            # Same verified email as an existing password account: link the two.
            user.google_sub = profile["sub"]
            user.avatar_url = user.avatar_url or profile.get("picture")
        else:
            user = await repo.create(
                User(
                    email=profile["email"],
                    full_name=profile.get("name"),
                    google_sub=profile["sub"],
                    avatar_url=profile.get("picture"),
                    # Must choose role, school and class before approval (spec 016 AC-7).
                    status=UserStatus.incomplete.value,
                )
            )
    if not user.is_active:
        return _frontend_redirect({"error": "This account is disabled."})
    await session.commit()
    return _frontend_redirect({"token": create_access_token(user.id)})


async def _google_profile(code: str) -> dict[str, str]:
    assert settings.GOOGLE_CLIENT_SECRET is not None  # noqa: S101  # checked by google_enabled
    async with httpx.AsyncClient(timeout=10.0) as client:
        token = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET.get_secret_value(),
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        token.raise_for_status()
        # The access token came straight from Google over TLS; ask Google who it belongs to.
        info = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {token.json()['access_token']}"},
        )
        info.raise_for_status()
        return dict(info.json())
