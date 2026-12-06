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
