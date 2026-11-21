"""Errors raised while parsing or wiring a pipeline definition."""

from __future__ import annotations


class PipelineDefinitionError(ValueError):
    """Base class for invalid pipeline definitions."""


class DuplicateBlockInstanceError(PipelineDefinitionError):
    """Two block instances share the same id."""


class UnknownBlockError(PipelineDefinitionError):
    """A block id or instance id does not resolve."""


class UnknownPortError(PipelineDefinitionError):
    """A link names a port the block does not have."""


class MissingRequiredInputError(PipelineDefinitionError):
    """A required input has no incoming link."""


class MultipleInputLinksError(PipelineDefinitionError):
    """More than one link feeds a single input port."""


class IncompatiblePortTypeError(PipelineDefinitionError):
    """An output's type cannot feed an input's type."""


class NonLinearPipelineError(PipelineDefinitionError):
    """A block has more than one upstream or downstream neighbour."""


class CycleError(PipelineDefinitionError):
    """The links form a cycle, so no execution order exists."""
