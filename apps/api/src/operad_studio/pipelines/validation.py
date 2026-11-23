"""Structured results for validating a pipeline draft.

The rules themselves live in :class:`~operad_studio.pipelines.manager.PipelineManager`.
This module only defines the values returned to a client that wants to check a
draft without starting a run, so a UI can highlight the offending block and
port instead of parsing an exception message.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IssueSeverity = Literal["error", "warning"]
IssueSide = Literal["input", "output"]


class ValidationIssue(BaseModel):
    """One problem found in a pipeline definition."""

    model_config = ConfigDict(frozen=True)

    code: str = Field(min_length=1, description="Stable machine-readable issue code.")
    message: str = Field(min_length=1, description="Human-readable explanation.")
    severity: IssueSeverity = "error"
    block: str | None = None
    port: str | None = None
    side: IssueSide | None = None


class ValidationReport(BaseModel):
    """Outcome of validating a draft: every issue found, not just the first."""

    model_config = ConfigDict(frozen=True)

    valid: bool
    issues: tuple[ValidationIssue, ...] = ()
