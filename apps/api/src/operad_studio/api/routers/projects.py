"""HTTP routes for creating and listing projects."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from operad_studio.api.pagination import ListLimit, ListOffset
from operad_studio.api.project_store import (
    DuplicateProjectNameError,
    ProjectHasActiveRunsError,
    ProjectStore,
)
from operad_studio.api.schemas import (
    CreateProjectRequest,
    ProjectContext,
    ProjectInfo,
    ProjectSummary,
    RenameProjectRequest,
)

router = APIRouter(tags=["projects"])


def _get_store(request: Request) -> ProjectStore:
    store: ProjectStore = request.app.state.project_store
    return store


ProjectStoreDep = Annotated[ProjectStore, Depends(_get_store)]


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(body: CreateProjectRequest, store: ProjectStoreDep) -> ProjectInfo:
    """Create a project with a unique name."""
    try:
        return store.create(body.name)
    except DuplicateProjectNameError as error:
        raise HTTPException(status_code=409, detail="project name is already in use") from error


@router.get("/projects")
def list_projects(
    store: ProjectStoreDep, limit: ListLimit = None, offset: ListOffset = 0
) -> list[ProjectSummary]:
    """List projects in creation order with counts and recent activity."""
    return store.list(limit=limit, offset=offset)


@router.get("/projects/{project_id}/context")
def get_project_context(project_id: str, store: ProjectStoreDep) -> ProjectContext:
    """Return a project with its pipelines, data files, runs, and artifacts."""
    context = store.context(project_id)
    if context is None:
        raise HTTPException(status_code=404, detail=f"unknown project {project_id!r}")
    return context


@router.get("/projects/{project_id}")
def get_project(project_id: str, store: ProjectStoreDep) -> ProjectInfo:
    project = store.get(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="unknown project")
    return project


@router.patch("/projects/{project_id}")
def rename_project(
    project_id: str, body: RenameProjectRequest, store: ProjectStoreDep
) -> ProjectInfo:
    """Rename a project."""
    try:
        updated = store.rename(project_id, body.name)
    except DuplicateProjectNameError as error:
        raise HTTPException(status_code=409, detail="project name is already in use") from error
    if updated is None:
        raise HTTPException(status_code=404, detail=f"unknown project {project_id!r}")
    return updated


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, store: ProjectStoreDep) -> None:
    """Delete a project and its local files and artifacts."""
    try:
        deleted = store.delete(project_id)
    except ProjectHasActiveRunsError as error:
        raise HTTPException(
            status_code=409, detail="cancel active project runs before deleting the project"
        ) from error
    if not deleted:
        raise HTTPException(status_code=404, detail=f"unknown project {project_id!r}")
