"""HTTP routes for creating and listing projects."""

from tempfile import TemporaryFile
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from operad_studio.api.errors import UnknownProjectError
from operad_studio.api.pagination import ListLimit, ListOffset
from operad_studio.api.project_archive import (
    CHUNK_SIZE,
    MAX_ARCHIVE_BYTES,
    ArchiveError,
    ImportedProject,
    ProjectArchiveStore,
    ProjectName,
)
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
from operad_studio.paths import get_paths

router = APIRouter(tags=["projects"])


def _get_store(request: Request) -> ProjectStore:
    store: ProjectStore = request.app.state.project_store
    return store


ProjectStoreDep = Annotated[ProjectStore, Depends(_get_store)]


def _get_archives(request: Request) -> ProjectArchiveStore:
    store: ProjectArchiveStore = request.app.state.project_archives
    return store


ProjectArchiveDep = Annotated[ProjectArchiveStore, Depends(_get_archives)]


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


@router.get("/projects/{project_id}/export", response_class=StreamingResponse)
def export_project(project_id: str, archives: ProjectArchiveDep) -> StreamingResponse:
    """Download saved pipelines and input files as a portable ZIP."""
    # Keep the file open until the response has finished streaming.
    archive = TemporaryFile(dir=get_paths().data)  # noqa: SIM115
    try:
        name = archives.export(project_id, archive)
        size = archive.tell()
        archive.seek(0)
    except UnknownProjectError as error:
        archive.close()
        raise HTTPException(status_code=404, detail=f"unknown project {project_id!r}") from error
    except ArchiveError as error:
        archive.close()
        raise HTTPException(status_code=422, detail=str(error)) from error
    except OSError as error:
        archive.close()
        raise HTTPException(
            status_code=500, detail="Could not write the project archive."
        ) from error
    except BaseException:
        archive.close()
        raise
    return StreamingResponse(
        iter(lambda: archive.read(CHUNK_SIZE), b""),
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}.zip",
            "Content-Length": str(size),
        },
        background=BackgroundTask(archive.close),
    )


@router.post(
    "/projects/import",
    status_code=status.HTTP_201_CREATED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def import_project(
    request: Request,
    archives: ProjectArchiveDep,
    name: Annotated[ProjectName | None, Query()] = None,
) -> ImportedProject:
    """Restore a ZIP sent as the request body, into a new project."""
    try:
        with TemporaryFile(dir=get_paths().data) as archive:
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_ARCHIVE_BYTES:
                    raise HTTPException(
                        status_code=413, detail="The project archive exceeds 1 GiB."
                    )
                if chunk:
                    await run_in_threadpool(archive.write, chunk)
            await run_in_threadpool(archive.seek, 0)
            return await run_in_threadpool(archives.restore, archive, name)
    except ArchiveError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except DuplicateProjectNameError as error:
        raise HTTPException(
            status_code=409, detail="Project name is already in use. Choose a different name."
        ) from error
    except OSError as error:
        raise HTTPException(
            status_code=500, detail="Could not write the imported project to disk."
        ) from error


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
