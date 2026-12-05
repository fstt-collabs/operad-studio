"""Structured results for validating a pipeline draft.

The rules themselves live in :class:`~operad_studio.pipelines.manager.PipelineManager`.
This module only defines the values returned to a client that wants to check a
draft without starting a run, so a UI can highlight the offending block and
port instead of parsing an exception message.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from operad_studio.issues import (
    IssueSeverity as IssueSeverity,
)
from operad_studio.issues import (
    IssueSide as IssueSide,
)
from operad_studio.issues import (
    ValidationIssue as ValidationIssue,
)


class ValidationReport(BaseModel):
    """Outcome of validating a draft: every issue found, not just the first."""

    model_config = ConfigDict(frozen=True)

    valid: bool
    issues: tuple[ValidationIssue, ...] = ()
