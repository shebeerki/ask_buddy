"""Password hashing and JWT access tokens (spec 003)."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.config import settings

_hasher = PasswordHash.recommended()  # argon2id

# Hash of a random password, verified against when the email is unknown, so a login attempt
# takes the same time whether or not the account exists.
_DUMMY_HASH = _hasher.hash(uuid.uuid4().hex)


class InvalidTokenError(Exception):
    pass


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    if hashed is None:
        _hasher.verify(password, _DUMMY_HASH)
        return False
    return _hasher.verify(password, hashed)


def create_access_token(user_id: uuid.UUID, *, expires_minutes: int | None = None) -> str:
    now = datetime.now(UTC)
    minutes = expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(
        payload, settings.JWT_SECRET.get_secret_value(), algorithm=settings.JWT_ALGORITHM
    )


def decode_access_token(token: str) -> uuid.UUID:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET.get_secret_value(),
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidTokenError(str(exc)) from exc


def create_state_token(nonce: str) -> str:
    """Short-lived signed value for the OAuth `state` cookie (CSRF protection)."""
    now = datetime.now(UTC)
    payload = {"nonce": nonce, "purpose": "oauth_state", "exp": now + timedelta(minutes=10)}
    return jwt.encode(
        payload, settings.JWT_SECRET.get_secret_value(), algorithm=settings.JWT_ALGORITHM
    )


def read_state_token(token: str) -> str:
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET.get_secret_value(), algorithms=[settings.JWT_ALGORITHM]
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    if payload.get("purpose") != "oauth_state":
        raise InvalidTokenError("not a state token")
    return str(payload["nonce"])
