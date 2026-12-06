"""Regression and visualization examples for a small energy dataset."""

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

NAME = "Seed: Energy analysis"
FILE_NAME = "energy.csv"
CSV = b"""temperature,hours,energy
18,4,22
21,5,28
24,3,24
26,6,38
29,7,45
32,8,54
20,2,17
25,4,30
27,5,36
31,6,46
19,3,20
30,8,52
"""


def overview(file_id: str) -> Example:
    return Example(
        pipeline(
            "Energy overview",
            (
                csv_source(file_id),
                node("scatter", "viz.scatter", 1, x_col="temperature", y_col="energy"),
                node("histogram", "viz.histogram", 1, 1, column="energy", bins=5),
            ),
            wire("source.data", "scatter.data"),
            wire("source.data", "histogram.data"),
        ),
        artifacts=(("scatter", "plot"), ("histogram", "plot")),
    )


def evaluate(file_id: str) -> Example:
    return Example(
        pipeline(
            "Evaluate an energy predictor",
            (
                csv_source(file_id),
                node(
                    "split", "data.train_test_split", 1, random_state=13, test_size=0.33
                ),
                node("fit", "model.train", 2, target="energy"),
                node("metrics", "eval.regression_metrics", 3, target="energy"),
            ),
            wire("source.data", "split.data"),
            wire("split.train", "fit.data"),
            wire("split.test", "metrics.data"),
            wire("fit.model", "metrics.model"),
        ),
        artifacts=(("fit", "sklearn.model"),),
    )


def trends(file_id: str) -> Example:
    return Example(
        pipeline(
            "Energy trends and correlations",
            (
                csv_source(file_id),
                node("line", "viz.line", 1, x_col="temperature", y_col="energy"),
                node("correlation", "viz.correlation_heatmap", 1, 1),
            ),
            wire("source.data", "line.data"),
            wire("source.data", "correlation.data"),
        ),
        artifacts=(("line", "plot"), ("correlation", "plot")),
    )


def high_consumption(file_id: str) -> Example:
    return Example(
        pipeline(
            "Inspect high-consumption readings",
            (
                csv_source(file_id),
                node(
                    "filter",
                    "data.filter_rows",
                    1,
                    column="energy",
                    operation="gte",
                    value=35,
                ),
                node("sample", "data.sample", 2, n_samples=3, random_state=23),
                node("box", "viz.box", 3, column="energy"),
            ),
            wire("source.data", "filter.data"),
            wire("filter.data", "sample.data"),
            wire("sample.data", "box.data"),
        ),
        artifacts=(("box", "plot"),),
    )


def cross_validated(file_id: str) -> Example:
    return Example(
        pipeline(
            "Cross-validate an energy model",
            (
                csv_source(file_id),
                node(
                    "fold",
                    "data.k_fold_split",
                    1,
                    n_splits=3,
                    fold=2,
                    shuffle=True,
                    random_state=13,
                ),
                node("fit", "model.linear_regression", 2, target="energy"),
                node("metrics", "eval.regression_metrics", 3, target="energy"),
                node("residuals", "viz.residual_plot", 3, 1, target="energy"),
            ),
            wire("source.data", "fold.data"),
            wire("fold.train", "fit.data"),
            wire("fold.test", "metrics.data"),
            wire("fit.model", "metrics.model"),
            wire("fold.test", "residuals.data"),
            wire("fit.model", "residuals.model"),
        ),
        artifacts=(("fit", "sklearn.model"), ("residuals", "plot")),
    )


EXPORT_NAME = "showcase-energy-predictions.csv"


def predict(file_id: str, model_id: str) -> Example:
    return Example(
        pipeline(
            "Reuse the energy predictor",
            (
                csv_source(file_id, row=1),
                node("artifact", "artifact.load", 0, artifact_id=model_id),
                node("model", "model.load", 1),
                node(
                    "predict", "model.predict", 2, prediction_column="estimated_energy"
                ),
                node("export", "export.dataset", 3, name=EXPORT_NAME),
            ),
            wire("artifact.artifact", "model.artifact"),
            wire("model.model", "predict.model"),
            wire("source.data", "predict.data"),
            wire("predict.data", "export.data"),
        ),
        exports=(EXPORT_NAME,),
    )
