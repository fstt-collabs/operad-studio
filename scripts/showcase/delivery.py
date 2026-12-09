"""Classification and data preparation examples for local deliveries."""

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

NAME = "Seed: Delivery analysis"
FILE_NAME = "deliveries.csv"
CSV = b"""distance_km,stops,load_kg,route,late
2,1,4,urban,0
3,1,8,urban,0
4,2,12,urban,0
5,2,16,suburban,0
12,5,24,rural,1
13,5,32,rural,1
14,6,36,rural,1
15,7,40,rural,1
6,2,15,suburban,0
7,3,18,suburban,0
11,5,25,suburban,1
16,7,42,rural,1
"""


EXPORT_NAME = "showcase-deliveries-scaled.csv"
CLASSIFICATION_COLUMNS = ["distance_km", "stops", "load_kg", "late"]


def prepare(file_id: str) -> Example:
    return Example(
        pipeline(
            "Scale delivery features",
            (
                csv_source(file_id),
                node("scale", "features.scale", 1, columns=["distance_km", "load_kg"]),
                node("export", "export.dataset", 2, name=EXPORT_NAME),
            ),
            wire("source.data", "scale.data"),
            wire("scale.data", "export.data"),
        ),
        exports=(EXPORT_NAME,),
    )


def classify(file_id: str) -> Example:
    return Example(
        pipeline(
            "Classify late deliveries",
            (
                csv_source(file_id),
                node(
                    "select", "data.select_columns", 1, columns=CLASSIFICATION_COLUMNS
                ),
                node(
                    "split",
                    "data.train_test_split",
                    2,
                    random_state=17,
                    test_size=0.33,
                    stratify_column="late",
                ),
                node("fit", "model.logistic_regression", 3, target="late"),
                node("metrics", "eval.classification_metrics", 4, target="late"),
                node("matrix", "viz.confusion_matrix", 4, 1, target="late"),
            ),
            wire("source.data", "select.data"),
            wire("select.data", "split.data"),
            wire("split.train", "fit.data"),
            wire("split.test", "metrics.data"),
            wire("fit.model", "metrics.model"),
            wire("split.test", "matrix.data"),
            wire("fit.model", "matrix.model"),
        ),
        artifacts=(("fit", "sklearn.model"), ("matrix", "plot")),
    )


def distribution(file_id: str) -> Example:
    return Example(
        pipeline(
            "Delivery distance distribution",
            (
                csv_source(file_id),
                node("histogram", "viz.histogram", 1, column="distance_km", bins=6),
            ),
            wire("source.data", "histogram.data"),
        ),
        artifacts=(("histogram", "plot"),),
    )


def route_summary(file_id: str) -> Example:
    return Example(
        pipeline(
            "Summarize delivery routes",
            (
                csv_source(file_id),
                node(
                    "group",
                    "data.group_by",
                    1,
                    group_by=["route"],
                    columns=["distance_km", "load_kg"],
                    aggregation="mean",
                    sort=True,
                ),
                node("chart", "viz.bar", 2, x_col="route", y_col="distance_km_mean"),
                node(
                    "export",
                    "export.dataset",
                    2,
                    1,
                    name="showcase-delivery-routes.csv",
                ),
            ),
            wire("source.data", "group.data"),
            wire("group.data", "chart.data"),
            wire("group.data", "export.data"),
        ),
        artifacts=(("chart", "plot"),),
        exports=("showcase-delivery-routes.csv",),
    )


def tree_evaluation(file_id: str) -> Example:
    return Example(
        pipeline(
            "Evaluate a delivery decision tree",
            (
                csv_source(file_id),
                node(
                    "select", "data.select_columns", 1, columns=CLASSIFICATION_COLUMNS
                ),
                node(
                    "fold",
                    "data.k_fold_split",
                    2,
                    n_splits=3,
                    fold=2,
                    shuffle=True,
                    random_state=29,
                ),
                node("fit", "model.decision_tree", 3, target="late", random_state=29),
                node("metrics", "eval.classification_metrics", 4, target="late"),
                node("importance", "viz.feature_importance", 4, 1),
            ),
            wire("source.data", "select.data"),
            wire("select.data", "fold.data"),
            wire("fold.train", "fit.data"),
            wire("fold.test", "metrics.data"),
            wire("fit.model", "metrics.model"),
            wire("fit.model", "importance.model"),
        ),
        artifacts=(("fit", "sklearn.model"), ("importance", "plot")),
    )
