"""Unsupervised model training blocks backed by scikit-learn."""

from __future__ import annotations

import pickle
from collections.abc import Callable, Mapping
from typing import Any, Literal, Self

import pandas as pd
from pydantic import BaseModel, Field, model_validator
from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
from sklearn.decomposition import PCA, TruncatedSVD
from sklearn.mixture import GaussianMixture

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port, visible_when
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Model, as_dataset

LogSink = Callable[[str], None]

_MODEL_INPUTS = (Port(name="data", data_type=DATASET),)
_MODEL_OUTPUTS = (
    Port(name="model", data_type=MODEL),
    Port(name="model_file", data_type=ARTIFACT),
)


class _UnsupervisedTrainConfig(BaseModel):
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns to fit on; empty uses all numeric columns.",
    )


class KMeansConfig(_UnsupervisedTrainConfig):
    n_clusters: int = Field(default=8, ge=1, description="Number of clusters to form.")
    init: Literal["k-means++", "random"] = Field(
        default="k-means++", description="Method for initialization."
    )
    n_init: int | Literal["auto"] = Field(
        default="auto", description="Number of times k-means runs with different centroid seeds."
    )
    max_iter: int = Field(
        default=300, ge=1, description="Maximum number of iterations for a single run."
    )
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Random seed for reproducibility."
    )


class DbscanConfig(_UnsupervisedTrainConfig):
    eps: float = Field(
        default=0.5,
        gt=0.0,
        allow_inf_nan=False,
        description="Maximum distance between two samples for one to be considered a neighbor.",
    )
    min_samples: int = Field(
        default=5, ge=1, description="Number of samples in a neighborhood for a core point."
    )
    metric: Literal["euclidean", "manhattan", "chebyshev", "minkowski"] = Field(
        default="euclidean", description="Distance metric used to compute distances between points."
    )


class AgglomerativeConfig(_UnsupervisedTrainConfig):
    n_clusters: int = Field(default=2, ge=1, description="Number of clusters to find.")
    linkage: Literal["ward", "complete", "average", "single"] = Field(
        default="ward", description="Linkage criterion to use."
    )
    metric: Literal["euclidean", "l1", "l2", "manhattan", "cosine"] = Field(
        default="euclidean",
        description="Metric used to compute the linkage. Ward always uses Euclidean distance.",
        json_schema_extra=visible_when(
            linkage=["complete", "average", "single"], clear_when_hidden=True
        ),
    )

    @model_validator(mode="after")
    def _ward_metric(self) -> Self:
        if self.linkage == "ward" and self.metric not in ("euclidean", "l2"):
            raise ValueError("ward linkage requires the euclidean metric")
        return self


class GaussianMixtureConfig(_UnsupervisedTrainConfig):
    n_components: int = Field(default=1, ge=1, description="Number of mixture components.")
    covariance_type: Literal["full", "tied", "diag", "spherical"] = Field(
        default="full", description="Type of covariance parameters to use."
    )
    max_iter: int = Field(default=100, ge=1, description="Number of EM iterations to perform.")
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Random seed for reproducibility."
    )


class PcaConfig(_UnsupervisedTrainConfig):
    n_components: int | None = Field(
        default=None, ge=1, description="Number of components to keep; null keeps all."
    )
    whiten: bool = Field(
        default=False, description="Scale components to unit variance after projection."
    )
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Random seed for reproducibility."
    )


class TruncatedSvdConfig(_UnsupervisedTrainConfig):
    n_components: int = Field(default=2, ge=1, description="Desired dimensionality of output data.")
    n_iter: int = Field(
        default=5, ge=1, description="Number of iterations for randomized SVD solver."
    )
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Random seed for reproducibility."
    )


KMEANS = BlockDefinition.from_config_model(
    id="model.kmeans",
    category="Train",
    name="K-Means",
    version="0.1.0",
    description="Fit a K-Means clustering model and emit it as a model artifact.",
    config_model=KMeansConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

DBSCAN_BLOCK = BlockDefinition.from_config_model(
    id="model.dbscan",
    category="Train",
    name="DBSCAN",
    version="0.1.0",
    description="Fit a DBSCAN density-based clustering model and emit it as a model artifact.",
    config_model=DbscanConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

AGGLOMERATIVE_CLUSTERING = BlockDefinition.from_config_model(
    id="model.agglomerative_clustering",
    category="Train",
    name="Agglomerative Clustering",
    version="0.1.0",
    description="Fit a hierarchical agglomerative clustering model and emit it as an artifact.",
    config_model=AgglomerativeConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

GAUSSIAN_MIXTURE = BlockDefinition.from_config_model(
    id="model.gaussian_mixture",
    category="Train",
    name="Gaussian Mixture",
    version="0.1.0",
    description="Fit a Gaussian Mixture Model and emit it as a model artifact.",
    config_model=GaussianMixtureConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

PCA_BLOCK = BlockDefinition.from_config_model(
    id="model.pca",
    category="Train",
    name="PCA",
    version="0.1.0",
    description="Fit a Principal Component Analysis model and emit it as a model artifact.",
    config_model=PcaConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)

TRUNCATED_SVD = BlockDefinition.from_config_model(
    id="model.truncated_svd",
    category="Train",
    name="Truncated SVD",
    version="0.1.0",
    description="Fit a Truncated SVD dimensionality-reduction model and emit it as an artifact.",
    config_model=TruncatedSvdConfig,
    inputs=_MODEL_INPUTS,
    outputs=_MODEL_OUTPUTS,
)


def _resolve_features(frame: pd.DataFrame, *, features: list[str]) -> pd.DataFrame:
    if frame.empty:
        raise ValueError("cannot fit on an empty dataset")

    if features:
        if len(set(features)) != len(features):
            raise ValueError("features contain duplicate column names")
        missing = [column for column in features if column not in frame.columns]
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
        feature_columns = list(features)
    else:
        feature_columns = [str(column) for column in frame.select_dtypes(include="number").columns]

    if not feature_columns:
        raise ValueError("at least one feature column is required")

    selected: pd.DataFrame = frame[feature_columns]  # type: ignore[assignment]
    if bool(selected.isna().any().any()):
        raise ValueError("feature columns contain missing values")
    return selected


def _fit_unsupervised(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
    config_type: type[Any],
    build_estimator: Callable[[Any], Any],
) -> Mapping[str, Any]:
    settings = config_type.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    x = _resolve_features(frame, features=settings.features)
    estimator = build_estimator(settings)
    estimator.fit(x)
    ref: ArtifactRef = context.emit_artifact(pickle.dumps(estimator), kind="sklearn.model")
    log(
        f"fitted {type(estimator).__name__} on {len(frame)} rows "
        f"({len(x.columns)} features) as {ref.id}"
    )
    return {"model": Model(estimator, artifact=ref), "model_file": ref}


def run_kmeans(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a KMeans clustering model and emit it as a model artifact."""
    return _fit_unsupervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=KMeansConfig,
        build_estimator=lambda s: KMeans(
            n_clusters=s.n_clusters,
            init=s.init,
            n_init=s.n_init,
            max_iter=s.max_iter,
            random_state=s.random_state,
        ),
    )


def run_dbscan(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a DBSCAN clustering model and emit it as a model artifact."""
    return _fit_unsupervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=DbscanConfig,
        build_estimator=lambda s: DBSCAN(
            eps=s.eps,
            min_samples=s.min_samples,
            metric=s.metric,
        ),
    )


def run_agglomerative_clustering(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit an AgglomerativeClustering model and emit it as a model artifact."""
    return _fit_unsupervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=AgglomerativeConfig,
        build_estimator=lambda s: AgglomerativeClustering(
            n_clusters=s.n_clusters,
            linkage=s.linkage,
            metric=s.metric,
        ),
    )


def run_gaussian_mixture(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a GaussianMixture model and emit it as a model artifact."""
    return _fit_unsupervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=GaussianMixtureConfig,
        build_estimator=lambda s: GaussianMixture(
            n_components=s.n_components,
            covariance_type=s.covariance_type,
            max_iter=s.max_iter,
            random_state=s.random_state,
        ),
    )


def run_pca(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a PCA dimensionality-reduction model and emit it as a model artifact."""
    return _fit_unsupervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=PcaConfig,
        build_estimator=lambda s: PCA(
            n_components=s.n_components,
            whiten=s.whiten,
            random_state=s.random_state,
        ),
    )


def run_truncated_svd(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a TruncatedSVD dimensionality-reduction model and emit it as a model artifact."""
    return _fit_unsupervised(
        config=config,
        inputs=inputs,
        context=context,
        log=log,
        config_type=TruncatedSvdConfig,
        build_estimator=lambda s: TruncatedSVD(
            n_components=s.n_components,
            n_iter=s.n_iter,
            random_state=s.random_state,
        ),
    )


UNSUPERVISED_BLOCKS: tuple[BlockDefinition, ...] = (
    KMEANS,
    DBSCAN_BLOCK,
    AGGLOMERATIVE_CLUSTERING,
    GAUSSIAN_MIXTURE,
    PCA_BLOCK,
    TRUNCATED_SVD,
)
UNSUPERVISED_RUNNERS: dict[str, BlockRunnerLike] = {
    "model.kmeans": run_kmeans,
    "model.dbscan": run_dbscan,
    "model.agglomerative_clustering": run_agglomerative_clustering,
    "model.gaussian_mixture": run_gaussian_mixture,
    "model.pca": run_pca,
    "model.truncated_svd": run_truncated_svd,
}
