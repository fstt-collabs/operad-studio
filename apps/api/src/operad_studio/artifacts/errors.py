"""Errors raised by the artifact store."""

from __future__ import annotations


class ArtifactError(Exception):
    """Base class for artifact store errors."""


class ArtifactNotFoundError(ArtifactError):
    """No artifact is stored under the requested id."""


class ArtifactIntegrityError(ArtifactError):
    """Stored bytes or metadata do not match what was written."""
