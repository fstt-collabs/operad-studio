"""Supervised model training blocks backed by scikit-learn."""

from __future__ import annotations

import pickle
from collections.abc import Callable, Mapping
from typing import Annotated, Any, Literal

import pandas as pd
from pydantic import BaseModel, Field
from sklearn.ensemble import (
    GradientBoostingClassifier,
    GradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.svm import SVC, SVR
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port, visible_when
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Model, as_dataset

LogSink = Callable[[str], None]
TaskKind = Literal["classification", "regression"]

_MODEL_INPUTS = (Port(name="data", data_type=DATASET),)
_MODEL_OUTPUTS = (
    Port(name="model", data_type=MODEL),
    Port(name="model_file", data_type=ARTIFACT),
)


class _SupervisedTrainConfig(BaseModel):
    target: str = Field(min_length=1, description="Target column to predict.")
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns to train on; empty uses all columns except target.",
    )


class LinearRegressionConfig(_SupervisedTrainConfig):
    fit_intercept: bool = Field(
        default=True, description="Whether to calculate the intercept for this model."
    )
    positive: bool = Field(
        default=False, description="Force regression coefficients to be positive."
    )


class LogisticRegressionConfig(_SupervisedTrainConfig):
    C: float = Field(
        default=1.0,
        gt=0.0,
        allow_inf_nan=False,
        description="Inverse of regularization strength; smaller values mean stronger.",
    )
    fit_intercept: bool = Field(
        default=True, description="Whether to add an intercept to the decision function."
    )
    max_iter: int = Field(
        default=100, ge=1, description="Maximum number of iterations for the solver to converge."
    )
    solver: Literal["lbfgs", "liblinear", "newton-cg", "newton-cholesky", "sag", "saga"] = Field(
        default="lbfgs", description="Optimization algorithm."
    )
    random_state: int | None = Field(
        default=None,
        ge=0,
        le=4294967295,
        description="Random seed for solvers that shuffle the training data.",
        json_schema_extra=visible_when(solver=["liblinear", "sag", "saga"]),
    )


class DecisionTreeConfig(_SupervisedTrainConfig):
    task: TaskKind = Field(
        default="classification", description="Whether to train a classifier or regressor."
    )
    max_depth: int | None = Field(
        default=None, ge=1, description="Maximum depth of the tree; null means unlimited."
    )
    min_samples_split: int = Field(
        default=2, ge=2, description="Minimum number of samples required to split an internal node."
    )
    min_samples_leaf: int = Field(
        default=1, ge=1, description="Minimum number of samples required to be at a leaf node."
    )
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Random seed for reproducibility."
    )


class RandomForestConfig(_SupervisedTrainConfig):
    task: TaskKind = Field(
        default="classification", description="Whether to train a classifier or regressor."
    )
    n_estimators: int = Field(default=100, ge=1, description="Number of trees in the forest.")
    max_depth: int | None = Field(
        default=None, ge=1, description="Maximum depth of each tree; null means unlimited."
    )
    min_samples_split: int = Field(
        default=2, ge=2, description="Minimum number of samples required to split an internal node."
    )
    min_samples_leaf: int = Field(
        default=1, ge=1, description="Minimum number of samples required to be at a leaf node."
    )
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Random seed for reproducibility."
    )


class GradientBoostingConfig(_SupervisedTrainConfig):
    task: TaskKind = Field(
        default="classification", description="Whether to train a classifier or regressor."
    )
    n_estimators: int = Field(default=100, ge=1, description="Number of boosting stages.")
    learning_rate: float = Field(
        default=0.1,
        gt=0.0,
        allow_inf_nan=False,
        description="Shrinkage factor applied to each tree's contribution.",
    )
    max_depth: int = Field(
        default=3, ge=1, description="Maximum depth of the individual regression estimators."
    )
    subsample: float = Field(
        default=1.0,
        gt=0.0,
        le=1.0,
        allow_inf_nan=False,
        description="Fraction of samples used for fitting individual base learners.",
    )
    min_samples_split: int = Field(
        default=2, ge=2, description="Minimum number of samples required to split an internal node."
    )
    min_samples_leaf: int = Field(
        default=1, ge=1, description="Minimum number of samples required to be at a leaf node."
    )
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Random seed for reproducibility."
    )


class SvmConfig(_SupervisedTrainConfig):
    task: TaskKind = Field(
        default="classification", description="Whether to train a classifier or regressor."
    )
    C: float = Field(
        default=1.0, gt=0.0, allow_inf_nan=False, description="Regularization parameter."
    )
    kernel: Literal["linear", "poly", "rbf", "sigmoid"] = Field(
        default="rbf", description="Kernel type used in the algorithm."
    )
    degree: int = Field(
        default=3,
        ge=1,
        description="Degree of the polynomial kernel function.",
        json_schema_extra=visible_when(kernel=["poly"]),
    )
    gamma: Annotated[float, Field(ge=0.0, allow_inf_nan=False)] | Literal["scale", "auto"] = Field(
        default="scale",
        description="Kernel coefficient for rbf, poly, and sigmoid.",
        json_schema_extra=visible_when(kernel=["rbf", "poly", "sigmoid"]),
    )
    epsilon: float = Field(
        default=0.1,
        ge=0.0,
        allow_inf_nan=False,
        description="Epsilon-tube for SVR (ignored when task is classification).",
        json_schema_extra=visible_when(task=["regression"]),
    )
    random_state: int | None = Field(
        default=None,
        ge=0,
        le=4294967295,
        description="Random seed for SVC (ignored when task is regression).",
        json_schema_extra=visible_when(task=["classification"]),
    )


class KnnConfig(_SupervisedTrainConfig):
    task: TaskKind = Field(
        default="classification", description="Whether to train a classifier or regressor."
    )
    n_neighbors: int = Field(default=5, ge=1, description="Number of neighbors to use.")
    weights: Literal["uniform", "distance"] = Field(
        default="uniform", description="Weight function used in prediction."
    )
    metric: Literal["minkowski", "euclidean", "manhattan", "chebyshev"] = Field(
        default="minkowski", description="Distance metric for neighbor search."
    )
    p: int = Field(
        default=2,
        ge=1,
        description="Power parameter for the Minkowski metric.",
        json_schema_extra=visible_when(metric=["minkowski"]),
    )


LINEAR_REGRESSION = BlockDefinition.from_config_model(
    id="model.linear_regression",
    category="Train",
    name="Linear Regression",
    version="0.1.0",
    description="Fit an ordinary least-squares linear regression model.",
    config_model=LinearRegressionConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

LOGISTIC_REGRESSION = BlockDefinition.from_config_model(
    id="model.logistic_regression",
    category="Train",
    name="Logistic Regression",
    version="0.1.0",
    description="Fit a logistic regression classifier.",
    config_model=LogisticRegressionConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

DECISION_TREE = BlockDefinition.from_config_model(
    id="model.decision_tree",
    category="Train",
    name="Decision Tree",
    version="0.1.0",
    description="Fit a decision tree classifier or regressor.",
    config_model=DecisionTreeConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

RANDOM_FOREST = BlockDefinition.from_config_model(
    id="model.random_forest",
    category="Train",
    name="Random Forest",
    version="0.1.0",
    description="Fit a random forest classifier or regressor.",
    config_model=RandomForestConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

GRADIENT_BOOSTING = BlockDefinition.from_config_model(
    id="model.gradient_boosting",
    category="Train",
    name="Gradient Boosting",
    version="0.1.0",
    description="Fit a gradient boosting classifier or regressor.",
    config_model=GradientBoostingConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

SVM = BlockDefinition.from_config_model(
    id="model.svm",
    category="Train",
    name="Support Vector Machine",
    version="0.1.0",
    description="Fit a support vector classifier (SVC) or regressor (SVR).",
    config_model=SvmConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

KNN = BlockDefinition.from_config_model(
    id="model.knn",
    category="Train",
    name="k-Nearest Neighbors",
    version="0.1.0",
    description="Fit a k-nearest neighbors classifier or regressor.",
    config_model=KnnConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

SUPERVISED_BLOCKS: tuple[BlockDefinition, ...] = (
    LINEAR_REGRESSION,
    LOGISTIC_REGRESSION,
    DECISION_TREE,
    RANDOM_FOREST,
    GRADIENT_BOOSTING,
    SVM,
    KNN,
)


def _resolve_xy(
    frame: pd.DataFrame, *, target: str, features: list[str]
) -> tuple[pd.DataFrame, pd.Series]:
    if frame.empty:
        raise ValueError("cannot train on an empty dataset")
    if target not in frame.columns:
        raise ValueError(f"missing columns: {target}")

    if features:
        if len(set(features)) != len(features):
            raise ValueError("features contain duplicate column names")
        if target in features:
            raise ValueError(f"target column {target!r} cannot also be a feature")
        missing = [column for column in features if column not in frame.columns]
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
        feature_columns = list(features)
    else:
        feature_columns = [str(column) for column in frame.columns if column != target]

    if not feature_columns:
        raise ValueError("at least one feature column is required")

    y: pd.Series[Any] = frame[target]  # type: ignore[assignment]
    if bool(y.isna().any()):
        raise ValueError(f"target column {target!r} contains missing values")

    return frame[feature_columns], y  # type: ignore[return-value]


def _train_supervised(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
    config_type: type[Any],
    build_estimator: Callable[[Any], Any],
    check: Callable[[Any, pd.DataFrame, pd.Series], None] | None = None,
) -> Mapping[str, Any]:
    settings = config_type.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    x, y = _resolve_xy(frame, target=settings.target, features=settings.features)
    if check is not None:
        check(settings, x, y)
    estimator = build_estimator(settings)
    estimator.fit(x, y)
    ref: ArtifactRef = context.emit_artifact(pickle.dumps(estimator), kind="sklearn.model")
    log(
        f"fitted {type(estimator).__name__} on {len(frame)} rows "
        f"({len(x.columns)} features) as {ref.id}"
    )
    return {"model": Model(estimator, artifact=ref), "model_file": ref}


def run_linear_regression(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a LinearRegression model and emit it as a model artifact."""
    return _train_supervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=LinearRegressionConfig,
        build_estimator=lambda s: LinearRegression(
            fit_intercept=s.fit_intercept, positive=s.positive
        ),
    )


def run_logistic_regression(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a LogisticRegression classifier and emit it as a model artifact."""
    return _train_supervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=LogisticRegressionConfig,
        build_estimator=lambda s: LogisticRegression(
            C=s.C,
            fit_intercept=s.fit_intercept,
            max_iter=s.max_iter,
            solver=s.solver,
            random_state=s.random_state,
        ),
    )


def run_decision_tree(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a DecisionTreeClassifier or DecisionTreeRegressor and emit it as an artifact."""
    return _train_supervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=DecisionTreeConfig,
        build_estimator=lambda s: (
            DecisionTreeClassifier if s.task == "classification" else DecisionTreeRegressor
        )(
            max_depth=s.max_depth,
            min_samples_split=s.min_samples_split,
            min_samples_leaf=s.min_samples_leaf,
            random_state=s.random_state,
        ),
    )


def run_random_forest(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a RandomForestClassifier or RandomForestRegressor and emit it as an artifact."""
    return _train_supervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=RandomForestConfig,
        build_estimator=lambda s: (
            RandomForestClassifier if s.task == "classification" else RandomForestRegressor
        )(
            n_estimators=s.n_estimators,
            max_depth=s.max_depth,
            min_samples_split=s.min_samples_split,
            min_samples_leaf=s.min_samples_leaf,
            random_state=s.random_state,
        ),
    )


def run_gradient_boosting(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a GradientBoostingClassifier or GradientBoostingRegressor and emit it as an artifact."""
    return _train_supervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=GradientBoostingConfig,
        build_estimator=lambda s: (
            GradientBoostingClassifier if s.task == "classification" else GradientBoostingRegressor
        )(
            n_estimators=s.n_estimators,
            learning_rate=s.learning_rate,
            max_depth=s.max_depth,
            subsample=s.subsample,
            min_samples_split=s.min_samples_split,
            min_samples_leaf=s.min_samples_leaf,
            random_state=s.random_state,
        ),
    )


def run_svm(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit an SVC or SVR model and emit it as a model artifact."""

    def _build(s: SvmConfig) -> SVC | SVR:
        gamma: Any = s.gamma
        if s.task == "classification":
            return SVC(
                C=s.C,
                kernel=s.kernel,
                degree=s.degree,
                gamma=gamma,
                random_state=s.random_state,
            )
        return SVR(
            C=s.C,
            kernel=s.kernel,
            degree=s.degree,
            gamma=gamma,
            epsilon=s.epsilon,
        )

    return _train_supervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=SvmConfig,
        build_estimator=_build,
    )


def run_knn(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a KNeighborsClassifier or KNeighborsRegressor and emit it as an artifact."""

    def _check(settings: KnnConfig, x: pd.DataFrame, y: pd.Series) -> None:
        if settings.n_neighbors > len(x):
            raise ValueError(
                f"n_neighbors ({settings.n_neighbors}) cannot exceed the number "
                f"of training rows ({len(x)})"
            )

    return _train_supervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=KnnConfig,
        build_estimator=lambda s: (
            KNeighborsClassifier if s.task == "classification" else KNeighborsRegressor
        )(
            n_neighbors=s.n_neighbors,
            weights=s.weights,
            metric=s.metric,
            p=s.p,
        ),
        check=_check,
    )


SUPERVISED_RUNNERS: dict[str, BlockRunnerLike] = {
    "model.linear_regression": run_linear_regression,
    "model.logistic_regression": run_logistic_regression,
    "model.decision_tree": run_decision_tree,
    "model.random_forest": run_random_forest,
    "model.gradient_boosting": run_gradient_boosting,
    "model.svm": run_svm,
    "model.knn": run_knn,
}
