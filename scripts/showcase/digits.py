"""Leakage-free evaluation and checkpoint reuse on handwritten digits."""

from typing import cast

import pandas as pd
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

NAME = "Seed: Handwritten digit recognition"
TRAIN_FILE = "digits-training.csv"
HOLDOUT_FILE = "digits-holdout.csv"
RANKING_EXPORT = "showcase-digits-ranking.csv"
PREDICTIONS_EXPORT = "showcase-digits-predictions.csv"
PIXELS = [f"pixel_{index:02}" for index in range(64)]
COMPONENTS = [f"pca{index}" for index in range(24)]


def csv_files() -> tuple[bytes, bytes]:
    features, labels = load_digits(return_X_y=True)
    frame = pd.DataFrame(features.astype("uint8"), columns=PIXELS)
    frame.insert(0, "image_id", range(1, len(frame) + 1))
    frame["digit"] = labels
    train, holdout = train_test_split(
        frame, test_size=0.2, stratify=labels, random_state=23
    )
    return (
        cast(pd.DataFrame, train).sort_index().to_csv(index=False).encode(),
        cast(pd.DataFrame, holdout).sort_index().to_csv(index=False).encode(),
    )


def compare(train_file: str, holdout_file: str) -> Example:
    return Example(
        pipeline(
            "Compare digit classifiers after PCA",
            (
                csv_source(train_file),
                node("holdout", "data.load_csv", 0, 2, file_id=holdout_file),
                node(
                    "pca",
                    "model.pca",
                    1,
                    n_components=len(COMPONENTS),
                    features=PIXELS,
                    random_state=23,
                ),
                node("train_projection", "model.transform", 2),
                node("test_projection", "model.transform", 2, 2),
                node("svm", "model.svm", 3, target="digit", features=COMPONENTS, C=5),
                node(
                    "forest",
                    "model.random_forest",
                    3,
                    1,
                    target="digit",
                    features=COMPONENTS,
                    random_state=23,
                ),
                node(
                    "compare",
                    "eval.compare_models",
                    4,
                    1,
                    target="digit",
                    features=COMPONENTS,
                    metric="f1_macro",
                    candidate_names={
                        "svm.model": "RBF SVM",
                        "forest.model": "Random forest",
                    },
                ),
                node(
                    "matrix",
                    "viz.confusion_matrix",
                    4,
                    2,
                    target="digit",
                    features=COMPONENTS,
                    title="SVM errors on held-out digits",
                ),
                node("export", "export.dataset", 5, 1, name=RANKING_EXPORT),
            ),
            wire("source.data", "pca.data"),
            wire("source.data", "train_projection.data"),
            wire("holdout.data", "test_projection.data"),
            wire("pca.model", "train_projection.model"),
            wire("pca.model", "test_projection.model"),
            wire("train_projection.data", "svm.data"),
            wire("train_projection.data", "forest.data"),
            wire("test_projection.data", "compare.data"),
            wire("svm.model", "compare.models", slot="svm"),
            wire("forest.model", "compare.models", slot="forest"),
            wire("test_projection.data", "matrix.data"),
            wire("svm.model", "matrix.model"),
            wire("compare.table", "export.data"),
        ),
        artifacts=(
            ("pca", "sklearn.model"),
            ("svm", "sklearn.model"),
            ("forest", "sklearn.model"),
            ("matrix", "plot"),
        ),
        exports=(RANKING_EXPORT,),
    )


def train_network(train_file: str) -> Example:
    return Example(
        pipeline(
            "Train a digit recognition network",
            (
                csv_source(train_file),
                node(
                    "train",
                    "deep_learning.mlp_train",
                    1,
                    target="digit",
                    features=PIXELS,
                    task="classification",
                    epochs=30,
                    batch_size=64,
                    random_state=23,
                ),
            ),
            wire("source.data", "train.data"),
        ),
        artifacts=(("train", "torch.checkpoint"),),
    )


def predict(holdout_file: str, checkpoint: str) -> Example:
    return Example(
        pipeline(
            "Score held-out digits from a checkpoint",
            (
                csv_source(holdout_file, row=1),
                node("artifact", "artifact.load", 0, artifact_id=checkpoint),
                node("checkpoint", "deep_learning.load_checkpoint", 1),
                node(
                    "predict",
                    "deep_learning.mlp_predict",
                    2,
                    prediction_column="predicted_digit",
                ),
                node(
                    "select",
                    "data.select_columns",
                    3,
                    columns=["image_id", "digit", "predicted_digit"],
                ),
                node("export", "export.dataset", 4, name=PREDICTIONS_EXPORT),
            ),
            wire("source.data", "predict.data"),
            wire("artifact.artifact", "checkpoint.checkpoint"),
            wire("checkpoint.model", "predict.model"),
            wire("predict.data", "select.data"),
            wire("select.data", "export.data"),
        ),
        exports=(PREDICTIONS_EXPORT,),
    )
