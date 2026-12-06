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
                node("split", "data.train_test_split", 1, random_state=13, test_size=0.33),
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
