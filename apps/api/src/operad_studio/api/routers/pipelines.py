"""HTTP routes for stored pipeline definitions."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import AwareDatetime

from operad_studio.api.pagination import ListLimit, ListOffset
from operad_studio.api.pipeline_store import (
    DuplicatePipelineNameError,
    InvalidStoredDefinitionError,
    PipelineStore,
    StalePipelineRevisionError,
    UnknownProjectError,
)
from operad_studio.api.schemas import (
    CreatePipelineRequest,
    PipelineDetail,
    PipelineInfo,
    ValidatePipelineRequest,
)
from operad_studio.blocks import BlockRegistry
from operad_studio.pipelines import PipelineManager, ValidationReport

router = APIRouter(tags=["pipelines"])


def _get_store(request: Request) -> PipelineStore:
    store: PipelineStore = request.app.state.pipeline_store
    return store


def _get_registry(request: Request) -> BlockRegistry:
    registry: BlockRegistry = request.app.state.block_registry
    return registry


PipelineStoreDep = Annotated[PipelineStore, Depends(_get_store)]
BlockRegistryDep = Annotated[BlockRegistry, Depends(_get_registry)]


def _no_such_project(error: UnknownProjectError) -> HTTPException:
    return HTTPException(status_code=404, detail=f"unknown project {error.args[0]!r}")


@router.post("/projects/{project_id}/pipelines", status_code=status.HTTP_201_CREATED)
def create_pipeline(
    project_id: str, body: CreatePipelineRequest, store: PipelineStoreDep
) -> PipelineDetail:
    """Store a pipeline definition under a project."""
    try:
        return store.create(project_id, body.name, body.definition)
    except UnknownProjectError as error:
        raise _no_such_project(error) from error
    except DuplicatePipelineNameError as error:
        raise HTTPException(status_code=409, detail="pipeline name is already in use") from error


@router.get("/projects/{project_id}/pipelines")
def list_pipelines(
    project_id: str, store: PipelineStoreDep, limit: ListLimit = None, offset: ListOffset = 0
) -> list[PipelineInfo]:
    """List a project's stored pipelines oldest first."""
    try:
        return store.list(project_id, limit=limit, offset=offset)
    except UnknownProjectError as error:
        raise _no_such_project(error) from error


@router.post("/pipelines/validate")
def validate_pipeline(
    body: ValidatePipelineRequest, registry: BlockRegistryDep
) -> ValidationReport:
    """Validate a draft definition without storing it or starting a run."""
    return PipelineManager(registry).validate(body.model_dump(mode="json"))


@router.get("/pipelines/{pipeline_id}")
def get_pipeline(pipeline_id: str, store: PipelineStoreDep) -> PipelineDetail:
    """Return one stored pipeline and its definition."""
    try:
        pipeline = store.get(pipeline_id)
    except InvalidStoredDefinitionError as error:
        raise HTTPException(
            status_code=500, detail=f"stored pipeline {pipeline_id!r} is invalid"
        ) from error
    if pipeline is None:
        raise HTTPException(status_code=404, detail=f"unknown pipeline {pipeline_id!r}")
    return pipeline


@router.put("/pipelines/{pipeline_id}")
def update_pipeline(
    pipeline_id: str,
    body: CreatePipelineRequest,
    store: PipelineStoreDep,
    expected_updated_at: AwareDatetime | None = None,
) -> PipelineDetail:
    """Replace a pipeline's stored name and definition."""
    try:
        pipeline = store.update(
            pipeline_id,
            body.name,
            body.definition,
            expected_updated_at=expected_updated_at,
        )
    except StalePipelineRevisionError as error:
        raise HTTPException(status_code=412, detail="pipeline has changed") from error
    except DuplicatePipelineNameError as error:
        raise HTTPException(status_code=409, detail="pipeline name is already in use") from error
    if pipeline is None:
        raise HTTPException(status_code=404, detail=f"unknown pipeline {pipeline_id!r}")
    return pipeline


@router.delete("/pipelines/{pipeline_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_pipeline(pipeline_id: str, store: PipelineStoreDep) -> None:
    """Delete one saved pipeline."""
    if not store.delete(pipeline_id):
        raise HTTPException(status_code=404, detail=f"unknown pipeline {pipeline_id!r}")
