"""Helpers for timestamps stored in SQLite."""

from __future__ import annotations

from datetime import UTC, datetime


def as_utc(value: datetime) -> datetime:
    """Return an aware UTC datetime, including for values read from SQLite.

    SQLite has no timezone type, so a column written with an aware datetime
    comes back naive. Normalizing at the store boundary keeps API responses
    consistent between a create and a later read.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
