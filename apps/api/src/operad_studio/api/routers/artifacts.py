"""HTTP routes for reading stored artifact bytes."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response

from operad_studio.api.artifact_retention import ArtifactCleanupConflictError, ArtifactRetention
from operad_studio.api.pagination import ListLimit, ListOffset
from operad_studio.api.schemas import (
    ArtifactCleanupPreview,
    ArtifactCleanupRequest,
    ArtifactInfo,
    ArtifactPinRequest,
)
from operad_studio.api.table_preview import AGENT_SCAN_LIMIT, TableFormat, table_preview
from operad_studio.artifacts.errors import ArtifactIntegrityError, ArtifactNotFoundError
from operad_studio.artifacts.store import ArtifactStore

router = APIRouter(tags=["artifacts"])


def _get_store(request: Request) -> ArtifactStore:
    store: ArtifactStore = request.app.state.artifact_store
    return store


ArtifactStoreDep = Annotated[ArtifactStore, Depends(_get_store)]


def _get_retention(request: Request) -> ArtifactRetention:
    retention: ArtifactRetention = request.app.state.artifact_retention
    return retention


RetentionDep = Annotated[ArtifactRetention, Depends(_get_retention)]


@router.get("/projects/{project_id}/artifacts")
def list_project_artifacts(
    project_id: str, retention: RetentionDep, limit: ListLimit = None, offset: ListOffset = 0
) -> list[ArtifactInfo]:
    artifacts = retention.list_project_artifacts(project_id, limit=limit, offset=offset)
    if artifacts is None:
        raise HTTPException(status_code=404, detail="Unknown project.")
    return artifacts


@router.get("/artifacts/{artifact_id}")
def get_artifact(
    artifact_id: str, retention: RetentionDep, project_id: str | None = None
) -> ArtifactInfo:
    artifact = retention.get_artifact(artifact_id, project_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Unknown artifact.")
    return artifact


@router.get("/projects/{project_id}/artifacts/cleanup")
def preview_cleanup(
    project_id: str, retention: RetentionDep, keep: Annotated[int, Query(ge=1, le=1000)] = 5
) -> ArtifactCleanupPreview:
    preview = retention.preview(project_id, keep)
    if preview is None:
        raise HTTPException(status_code=404, detail="Unknown project.")
    return preview


@router.post("/projects/{project_id}/artifacts/cleanup")
def prune_artifacts(
    project_id: str, body: ArtifactCleanupRequest, retention: RetentionDep
) -> ArtifactCleanupPreview:
    try:
        result = retention.prune(project_id, body.keep, body.token)
    except ArtifactCleanupConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if result is None:
        raise HTTPException(status_code=404, detail="Unknown project.")
    return result


@router.patch(
    "/projects/{project_id}/artifacts/{artifact_id}/pin", status_code=status.HTTP_204_NO_CONTENT
)
def pin_artifact(
    project_id: str, artifact_id: str, body: ArtifactPinRequest, retention: RetentionDep
) -> None:
    if not retention.pin_artifact(project_id, artifact_id, body.pinned):
        raise HTTPException(status_code=404, detail="Artifact is unavailable in this project.")


@router.patch(
    "/projects/{project_id}/runs/{run_id}/artifact-pin", status_code=status.HTTP_204_NO_CONTENT
)
def pin_run(
    project_id: str, run_id: str, body: ArtifactPinRequest, retention: RetentionDep
) -> None:
    if not retention.pin_run(project_id, run_id, body.pinned):
        raise HTTPException(status_code=404, detail="Run is unavailable in this project.")


@router.get("/artifacts/{artifact_id}/content")
def get_artifact_content(
    artifact_id: str,
    store: ArtifactStoreDep,
    retention: RetentionDep,
    preview: bool = False,
    table: TableFormat | None = None,
    bounded: bool = False,
) -> Response:
    """Return verified artifact bytes or a bounded prefix for preview."""
    if retention.is_pruned(artifact_id):
        raise HTTPException(status_code=410, detail="This artifact was pruned.")
    try:
        if table is not None:
            with store.open_text_preview(artifact_id) as file:
                return table_preview(file, table, scan_limit=AGENT_SCAN_LIMIT if bounded else None)
        content = store.read(artifact_id, limit=64 * 1024 + 1 if preview else None)
        filename = store.get_metadata(artifact_id).filename
    except ArtifactNotFoundError:
        raise HTTPException(status_code=404, detail=f"unknown artifact {artifact_id!r}") from None
    except ArtifactIntegrityError:
        raise HTTPException(
            status_code=500, detail="artifact failed checksum verification"
        ) from None
    disposition = f'attachment; filename="artifact-{artifact_id}"'
    if filename:
        disposition += f"; filename*=UTF-8''{quote(filename, safe='')}"
    return Response(
        content=content,
        media_type=_media_type(content),
        headers={"Content-Disposition": disposition},
    )


def _media_type(content: bytes) -> str:
    """Identify image formats the project workspace can preview safely."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    if b"<svg" in content[:512].lower():
        return "image/svg+xml"
    return "application/octet-stream"
