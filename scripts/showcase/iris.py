"""Examples using scikit-learn's bundled Iris dataset."""

from typing import cast

from sklearn.datasets import load_iris
from sklearn.utils import Bunch

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

FILE_NAME = "iris.csv"
EXPORT_NAME = "showcase-iris-features.csv"


def csv_bytes() -> bytes:
    """Return the canonical 150-row Iris dataset without a network dependency."""
    dataset = cast(Bunch, load_iris(as_frame=True))
    frame = dataset.frame
    frame["target"] = frame["target"].map(dict(enumerate(dataset.target_names)))
    return frame.to_csv(index=False, float_format="%.1f").encode("utf-8")


def classify(file_id: str) -> Example:
    return Example(
        pipeline(
            "Classify Iris species",
            (
                csv_source(file_id),
                node(
                    "split",
                    "data.train_test_split",
                    1,
                    random_state=41,
                    test_size=0.25,
                    stratify_column="target",
                ),
                node(
                    "forest", "model.random_forest", 2, target="target", random_state=41
                ),
                node("metrics", "eval.classification_metrics", 3, target="target"),
                node("matrix", "viz.confusion_matrix", 3, 1, target="target"),
                node("importance", "viz.feature_importance", 4, target="target"),
            ),
            wire("source.data", "split.data"),
            wire("split.train", "forest.data"),
            wire("split.test", "metrics.data"),
            wire("forest.model", "metrics.model"),
            wire("split.test", "matrix.data"),
            wire("forest.model", "matrix.model"),
            wire("forest.model", "importance.model"),
        ),
        artifacts=(
            ("forest", "sklearn.model"),
            ("matrix", "plot"),
            ("importance", "plot"),
        ),
    )


def visualize(file_id: str) -> Example:
    return Example(
        pipeline(
            "Explore Iris measurements",
            (
                csv_source(file_id),
                node(
                    "scatter",
                    "viz.scatter",
                    1,
                    x_col="petal length (cm)",
                    y_col="petal width (cm)",
                    hue_col="target",
                ),
                node(
                    "histogram",
                    "viz.histogram",
                    1,
                    1,
                    column="sepal length (cm)",
                    bins=8,
                ),
                node("correlation", "viz.correlation_heatmap", 1, 2),
            ),
            wire("source.data", "scatter.data"),
            wire("source.data", "histogram.data"),
            wire("source.data", "correlation.data"),
        ),
        artifacts=(
            ("scatter", "plot"),
            ("histogram", "plot"),
            ("correlation", "plot"),
        ),
    )


def export_features(file_id: str) -> Example:
    return Example(
        pipeline(
            "Export selected Iris features",
            (
                csv_source(file_id),
                node(
                    "select",
                    "data.select_columns",
                    1,
                    columns=["sepal length (cm)", "petal length (cm)", "target"],
                ),
                node("export", "export.dataset", 2, name=EXPORT_NAME),
            ),
            wire("source.data", "select.data"),
            wire("select.data", "export.data"),
        ),
        exports=(EXPORT_NAME,),
    )
