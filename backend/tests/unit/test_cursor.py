"""Signed keyset cursors (ADR 0017)."""

import uuid
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.api.pagination import (
    InvalidCursorError,
    decode_cursor,
    encode_cursor,
    list_name,
    read_cursor,
)

USER = uuid.uuid4()
KEY = (datetime(2026, 12, 11, 9, 30, tzinfo=UTC), uuid.uuid4())


def test_round_trip_keeps_types() -> None:
    name = list_name("admin-resources", {"status": "successful", "q": None})
    cursor = encode_cursor(USER, name, KEY)
    assert decode_cursor(cursor, USER, name) == KEY


def test_filters_are_part_of_the_list_name() -> None:
    a = list_name("x", {"b": 1, "a": "2", "c": None})
    assert a == list_name("x", {"a": "2", "b": 1})  # order and None filters don't matter
    assert a != list_name("x", {"a": "3", "b": 1})


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: c[:-2] + ("A" if c[-2] != "A" else "B") + c[-1],  # tag changed
        lambda c: "x" + c,  # body changed
        lambda c: c.replace(".", ""),  # no tag
        lambda c: "not-a-cursor",
    ],
)
def test_tampered_cursor_is_rejected(mutate: object) -> None:
    name = list_name("l", {})
    cursor = encode_cursor(USER, name, KEY)
    with pytest.raises(InvalidCursorError):
        decode_cursor(mutate(cursor), USER, name)  # type: ignore[operator]  # lambdas above


def test_cursor_of_another_user_or_list_is_rejected() -> None:
    name = list_name("l", {"status": "failed"})
    cursor = encode_cursor(USER, name, KEY)
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor, uuid.uuid4(), name)
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor, USER, list_name("l", {"status": "rejected"}))


def test_read_cursor_answers_400() -> None:
    assert read_cursor(None, USER, "l") is None
    with pytest.raises(HTTPException) as exc:
        read_cursor("junk", USER, "l")
    assert exc.value.status_code == 400
