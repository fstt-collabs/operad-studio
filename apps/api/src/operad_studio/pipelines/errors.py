"""Errors raised while parsing or wiring a pipeline definition."""

from __future__ import annotations

from operad_studio.pipelines.validation import ValidationIssue


class PipelineDefinitionError(ValueError):
    """Base class for invalid pipeline definitions."""

    issue: ValidationIssue | None = None


class DuplicateBlockInstanceError(PipelineDefinitionError):
    """Two block instances share the same id."""


class UnknownBlockError(PipelineDefinitionError):
    """A block id or instance id does not resolve."""


class UnknownPortError(PipelineDefinitionError):
    """A link names a port the block does not have."""


class MissingRequiredInputError(PipelineDefinitionError):
    """A required input has no incoming link."""


class MultipleInputLinksError(PipelineDefinitionError):
    """More than one link feeds the same input port or repeatable slot."""


class IncompatiblePortTypeError(PipelineDefinitionError):
    """An output's type cannot feed an input's type."""


class CycleError(PipelineDefinitionError):
    """The links form a cycle, so no execution order exists."""
