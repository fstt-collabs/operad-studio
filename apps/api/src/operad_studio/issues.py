"""Structured diagnostics shared by pipeline validation and execution."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IssueSeverity = Literal["error", "warning"]
IssueSide = Literal["input", "output"]


class ValidationIssue(BaseModel):
    """One problem with a pipeline or block."""

    model_config = ConfigDict(frozen=True)

    code: str = Field(min_length=1, description="Stable machine-readable issue code.")
    message: str = Field(min_length=1, description="Human-readable explanation.")
    severity: IssueSeverity = "error"
    block: str | None = None
    port: str | None = None
    side: IssueSide | None = None
    field_path: tuple[str | int, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
