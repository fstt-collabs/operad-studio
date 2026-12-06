"""Drafts that fail to validate and valid graphs that fail at runtime."""

from operad_studio.pipelines.errors import (
    IncompatiblePortTypeError,
    MissingRequiredInputError,
)
from operad_studio.status import RunStatus

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

NAME = "Seed: Pipeline errors"


def missing_connection(file_id: str) -> Example:
    return Example(
        pipeline(
            "Missing required connection",
            (csv_source(file_id), node("fit", "model.train", 1, target="energy")),
        ),
        status=None,
        invalid=MissingRequiredInputError,
    )


def incompatible_connection(file_id: str) -> Example:
    return Example(
        pipeline(
            "Incompatible connection",
            (
                csv_source(file_id),
                node("scatter", "viz.scatter", 1, x_col="temperature", y_col="energy"),
                node("fit", "model.train", 2, target="energy"),
            ),
            wire("source.data", "scatter.data"),
            wire("scatter.plot", "fit.data"),
        ),
        status=None,
        invalid=IncompatiblePortTypeError,
    )


def unknown_target(file_id: str) -> Example:
    return Example(
        pipeline(
            "Unknown training target",
            (
                csv_source(file_id),
                node("fit", "model.train", 1, target="missing_target"),
            ),
            wire("source.data", "fit.data"),
        ),
        status=RunStatus.FAILED,
        error_contains="missing_target",
    )


def unknown_column(file_id: str) -> Example:
    return Example(
        pipeline(
            "Unknown chart column",
            (
                csv_source(file_id),
                node("histogram", "viz.histogram", 1, column="missing_column"),
            ),
            wire("source.data", "histogram.data"),
        ),
        status=RunStatus.FAILED,
        error_contains="missing_column",
    )


def unknown_filter_column(file_id: str) -> Example:
    return Example(
        pipeline(
            "Unknown filter column",
            (
                csv_source(file_id),
                node(
                    "filter",
                    "data.filter_rows",
                    1,
                    column="missing_column",
                    operation="eq",
                    value=1,
                ),
            ),
            wire("source.data", "filter.data"),
        ),
        status=RunStatus.FAILED,
        error_contains="missing_column",
    )


def empty_chart(file_id: str) -> Example:
    return Example(
        pipeline(
            "Chart an empty result",
            (
                csv_source(file_id),
                node(
                    "filter",
                    "data.filter_rows",
                    1,
                    column="energy",
                    operation="gt",
                    value=1000,
                ),
                node("histogram", "viz.histogram", 2, column="energy"),
            ),
            wire("source.data", "filter.data"),
            wire("filter.data", "histogram.data"),
        ),
        status=RunStatus.FAILED,
        error_contains="empty dataset",
    )
