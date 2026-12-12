"""Keyset conditions for "newest first" lists (ADR 0017)."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, tuple_


def after_key(columns: Sequence[Any], key: Sequence[object] | None) -> ColumnElement[bool] | None:
    """Rows after `key` in a list sorted by `columns` descending: `(a, b) < (:a, :b)`."""
    if key is None:
        return None
    return tuple_(*columns) < tuple_(*key)
