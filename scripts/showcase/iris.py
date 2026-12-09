"""Examples using scikit-learn's bundled Iris dataset."""

from typing import cast

from sklearn.datasets import load_iris
from sklearn.utils import Bunch

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

NAME = "Seed: Iris analysis"
FILE_NAME = "iris.csv"
EXPORT_NAME = "showcase-iris-features.csv"
RANKING_EXPORT_NAME = "showcase-iris-model-ranking.csv"
CLUSTER_EXPORT_NAME = "showcase-iris-clusters.csv"
MEASUREMENTS = [
    "sepal length (cm)",
    "sepal width (cm)",
    "petal length (cm)",
    "petal width (cm)",
]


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


def compare(file_id: str) -> Example:
    return Example(
        pipeline(
            "Compare Iris classifiers",
            (
                csv_source(file_id, row=3),
                node(
                    "logistic",
                    "model.logistic_regression",
                    1,
                    target="target",
                    max_iter=500,
                    random_state=41,
                ),
                node(
                    "tree",
                    "model.decision_tree",
                    1,
                    1,
                    target="target",
                    random_state=41,
                ),
                node(
                    "forest",
                    "model.random_forest",
                    1,
                    2,
                    target="target",
                    random_state=41,
                ),
                node(
                    "compare",
                    "eval.compare_models",
                    2,
                    3,
                    target="target",
                    metric="f1_macro",
                    mode="cross_validation",
                    cv=5,
                    candidate_names={
                        "logistic.model": "Logistic regression",
                        "tree.model": "Decision tree",
                        "forest.model": "Random forest",
                    },
                ),
                node("export", "export.dataset", 3, 3, name=RANKING_EXPORT_NAME),
            ),
            wire("source.data", "logistic.data"),
            wire("source.data", "tree.data"),
            wire("source.data", "forest.data"),
            wire("source.data", "compare.data"),
            wire("logistic.model", "compare.models", slot="logistic"),
            wire("tree.model", "compare.models", slot="tree"),
            wire("forest.model", "compare.models", slot="forest"),
            wire("compare.table", "export.data"),
        ),
        artifacts=(
            ("logistic", "sklearn.model"),
            ("tree", "sklearn.model"),
            ("forest", "sklearn.model"),
        ),
        exports=(RANKING_EXPORT_NAME,),
    )


def cluster(file_id: str) -> Example:
    return Example(
        pipeline(
            "Cluster Iris measurements",
            (
                csv_source(file_id),
                node("scale", "features.fit_scaler", 1, columns=MEASUREMENTS),
                node(
                    "pca",
                    "model.pca",
                    2,
                    features=MEASUREMENTS,
                    n_components=2,
                    random_state=41,
                ),
                node("project", "model.transform", 3, 1),
                node("kmeans", "model.kmeans", 4, n_clusters=3, random_state=41),
                node("assign", "model.predict", 5, 1, prediction_column="cluster"),
                node(
                    "scatter",
                    "viz.scatter",
                    6,
                    x_col="pca0",
                    y_col="pca1",
                    hue_col="cluster",
                    title="Iris clusters in two principal components",
                ),
                node("export", "export.dataset", 6, 1, name=CLUSTER_EXPORT_NAME),
            ),
            wire("source.data", "scale.data"),
            wire("scale.data", "pca.data"),
            wire("scale.data", "project.data"),
            wire("pca.model", "project.model"),
            wire("project.data", "kmeans.data"),
            wire("project.data", "assign.data"),
            wire("kmeans.model", "assign.model"),
            wire("assign.data", "scatter.data"),
            wire("assign.data", "export.data"),
        ),
        artifacts=(
            ("scale", "sklearn.transformer"),
            ("pca", "sklearn.model"),
            ("kmeans", "sklearn.model"),
            ("scatter", "plot"),
        ),
        exports=(CLUSTER_EXPORT_NAME,),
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
