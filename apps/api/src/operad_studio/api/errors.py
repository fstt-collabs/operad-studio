"""Errors shared by the database stores."""

from __future__ import annotations


class UnknownProjectError(Exception):
    """Raised when a record references a project that does not exist."""
