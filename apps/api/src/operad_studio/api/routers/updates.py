from functools import lru_cache
from time import monotonic
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel

from operad_studio.releases import ReleaseError, available_release, release_install

router = APIRouter(tags=["updates"])


class UpdateStatus(BaseModel):
    status: Literal["disabled", "current", "available", "unavailable"]
    version: str | None = None
    notes: str | None = None
    url: str | None = None
    message: str | None = None


@lru_cache(maxsize=1)
def _check_release(repo: str | None, _interval: int) -> UpdateStatus:
    try:
        release = available_release(repo)
    except ReleaseError as exc:
        return UpdateStatus(status="unavailable", message=str(exc))
    if release is None:
        return UpdateStatus(status="current")
    return UpdateStatus(
        status="available", version=release.version, notes=release.notes, url=release.url
    )


@router.get("/updates")
def updates(response: Response) -> UpdateStatus:
    response.headers["Cache-Control"] = "no-store"
    marker = release_install()
    if marker is None:
        return UpdateStatus(status="disabled")
    return _check_release(marker.get("repo"), int(monotonic() // 600))
