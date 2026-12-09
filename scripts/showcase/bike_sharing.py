"""Chronological model evaluation on daily Capital Bikeshare rentals."""

from pathlib import Path

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

NAME = "Seed: Bike sharing demand"
FILE_NAME = "bike-sharing-daily.csv"
EXPORT_NAME = "showcase-bike-demand-ranking.csv"
FEATURES = [
    "season",
    "mnth",
    "holiday",
    "weekday",
    "workingday",
    "weathersit",
    "temp",
    "hum",
    "windspeed",
]


def csv_bytes() -> bytes:
    return (
        (Path(__file__).parent / "fixtures" / FILE_NAME)
        .read_text(encoding="utf-8")
        .encode()
    )


def compare(file_id: str) -> Example:
    return Example(
        pipeline(
            "Compare daily bike rental models",
            (
                csv_source(file_id, row=2),
                node(
                    "select",
                    "data.select_columns",
                    1,
                    2,
                    columns=[*FEATURES, "dteday", "cnt"],
                ),
                node(
                    "split",
                    "data.train_test_split",
                    2,
                    2,
                    shuffle=False,
                    test_size=0.25,
                ),
                node(
                    "linear",
                    "model.linear_regression",
                    3,
                    features=FEATURES,
                    target="cnt",
                ),
                node(
                    "boosted",
                    "model.gradient_boosting",
                    3,
                    1,
                    task="regression",
                    features=FEATURES,
                    target="cnt",
                    random_state=17,
                ),
                node(
                    "forest",
                    "model.random_forest",
                    3,
                    2,
                    task="regression",
                    features=FEATURES,
                    target="cnt",
                    random_state=17,
                ),
                node(
                    "compare",
                    "eval.compare_models",
                    4,
                    3,
                    target="cnt",
                    features=FEATURES,
                    metric="mean_absolute_error",
                    candidate_names={
                        "linear.model": "Linear regression",
                        "boosted.model": "Gradient boosting",
                        "forest.model": "Random forest",
                    },
                ),
                node(
                    "residuals",
                    "viz.residual_plot",
                    4,
                    1,
                    target="cnt",
                    features=FEATURES,
                    title="Gradient boosting residuals on later dates",
                ),
                node("export", "export.dataset", 5, 3, name=EXPORT_NAME),
            ),
            wire("source.data", "select.data"),
            wire("select.data", "split.data"),
            wire("split.train", "linear.data"),
            wire("split.train", "boosted.data"),
            wire("split.train", "forest.data"),
            wire("split.test", "compare.data"),
            wire("linear.model", "compare.models", slot="linear"),
            wire("boosted.model", "compare.models", slot="boosted"),
            wire("forest.model", "compare.models", slot="forest"),
            wire("split.test", "residuals.data"),
            wire("boosted.model", "residuals.model"),
            wire("compare.table", "export.data"),
        ),
        artifacts=(
            ("linear", "sklearn.model"),
            ("boosted", "sklearn.model"),
            ("forest", "sklearn.model"),
            ("residuals", "plot"),
        ),
        exports=(EXPORT_NAME,),
    )
