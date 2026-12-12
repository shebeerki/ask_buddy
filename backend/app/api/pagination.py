"""Keyset pages with signed, opaque cursors (ADR 0017).

A cursor is base64url(JSON {u, l, k}) + "." + base64url(HMAC-SHA256). `u` is the user it was
issued to, `l` names the list and its filters, `k` is the sort key of the last row on the page.
A cursor that fails the tag check, or that belongs to another user, list or filter, is rejected
with 400: the client never builds or reads cursors.
"""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from pydantic import BaseModel

from app.config import settings

# A key of its own, derived from JWT_SECRET, so a cursor can never pass as a token or vice versa.
_KEY = hmac.new(
    settings.JWT_SECRET.get_secret_value().encode(), b"askbuddy-cursor-v1", hashlib.sha256
).digest()


class InvalidCursorError(Exception):
    pass


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None
    total: int | None = None


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _jsonable(value: object) -> object:
    if isinstance(value, datetime):
        return {"t": value.isoformat()}
    if isinstance(value, uuid.UUID):
        return {"u": str(value)}
    return value


def _restore(value: object) -> object:
    if isinstance(value, dict) and len(value) == 1:
        if "t" in value:
            return datetime.fromisoformat(str(value["t"]))
        if "u" in value:
            return uuid.UUID(str(value["u"]))
    return value


def list_name(name: str, filters: dict[str, Any]) -> str:
    """The list and its filters, as one stable string: a cursor only works with the same ones."""
    clean = {k: str(v) for k, v in sorted(filters.items()) if v is not None}
    return f"{name}:{json.dumps(clean, sort_keys=True, separators=(',', ':'))}"


def encode_cursor(user_id: uuid.UUID, name: str, key: tuple[object, ...]) -> str:
    body = json.dumps(
        {"u": str(user_id), "l": name, "k": [_jsonable(v) for v in key]},
        separators=(",", ":"),
    ).encode()
    tag = hmac.new(_KEY, body, hashlib.sha256).digest()
    return f"{_b64(body)}.{_b64(tag)}"


def decode_cursor(cursor: str, user_id: uuid.UUID, name: str) -> tuple[object, ...]:
    try:
        body_part, tag_part = cursor.split(".", 1)
        body = _unb64(body_part)
        tag = _unb64(tag_part)
    except ValueError as exc:
        raise InvalidCursorError from exc
    if not hmac.compare_digest(tag, hmac.new(_KEY, body, hashlib.sha256).digest()):
        raise InvalidCursorError
    try:
        data = json.loads(body)
        if data["u"] != str(user_id) or data["l"] != name:
            raise InvalidCursorError
        return tuple(_restore(v) for v in data["k"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidCursorError from exc


def read_cursor(cursor: str | None, user_id: uuid.UUID, name: str) -> tuple[object, ...] | None:
    """For routes: None for the first page, the key otherwise, 400 for a bad cursor."""
    if cursor is None:
        return None
    try:
        return decode_cursor(cursor, user_id, name)
    except InvalidCursorError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor.") from None
