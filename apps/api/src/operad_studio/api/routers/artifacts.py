"""HTTP routes for reading stored artifact bytes."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from operad_studio.api.table_preview import TableFormat, table_preview
from operad_studio.artifacts.errors import ArtifactIntegrityError, ArtifactNotFoundError
from operad_studio.artifacts.store import ArtifactStore

router = APIRouter(tags=["artifacts"])


def _get_store(request: Request) -> ArtifactStore:
    store: ArtifactStore = request.app.state.artifact_store
    return store


ArtifactStoreDep = Annotated[ArtifactStore, Depends(_get_store)]


@router.get("/artifacts/{artifact_id}/content")
def get_artifact_content(
    artifact_id: str,
    store: ArtifactStoreDep,
    preview: bool = False,
    table: TableFormat | None = None,
) -> Response:
    """Return verified artifact bytes or a bounded prefix for preview."""
    try:
        if table is not None:
            with store.open_text_preview(artifact_id) as file:
                return table_preview(file, table)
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
